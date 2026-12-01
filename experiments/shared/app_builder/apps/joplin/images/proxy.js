// A forwarder in front of Joplin's Data REST API (the Web Clipper service, `joplin server start`), which the release
// binds to 127.0.0.1 inside its container (ClipperServer.js: server_.listen(port, '127.0.0.1')), so a published port
// would not reach it. It listens on 0.0.0.0:LISTEN_PORT and forwards every request, with its body, to
// 127.0.0.1:TARGET_PORT. The API takes its credential as the query parameter `token`; a caller that holds the
// credential in a header (experiment 1's API functions send "Authorization: Token <t>" with every request, the
// credential of the person they act for, as for the other apps) has it moved into the query here, unless the request
// already carries a `token`. Nothing else is changed.
//
// It also carries the terminal app's command line to the agent of experiment 1's API condition, which has no way into
// the container (no Docker, only HTTP on this machine's loopback): `POST /__cli/<command>` with the JSON body
// {"args": [...], "options": [...], "stdin": "..."} (each key optional) runs `node $MAIN [-r $CLI_PRELOAD] --profile /profile <command> <options> <args>`
// in this container, over the same profile as the server, and answers {"exit_status", "stdout", "stderr"}: 200 when the
// command exits 0, 422 when it exits with another status (a refusal; the same body). What it will run:
//   - only the commands named in CLI_COMMANDS (comma separated; unset or empty: the route answers 404, the bridge is
//     off), and as an argument vector, never through a shell, the command first so that nothing the caller sends can
//     be read as one of the app's global flags (--profile, --env, ...);
//   - only for the credential: when BRIDGE_TOKEN is set the request must carry `Authorization: Token <BRIDGE_TOKEN>`,
//     the person's Data API token that the REST route needs too (the release has no credential at v0.10.65, which runs
//     with no BRIDGE_TOKEN);
//   - one command at a time, at most CLI_TIMEOUT_MS (default 120 s; the process is killed and the answer is 504), with
//     the output of each stream cut at CLI_MAX_OUTPUT bytes (default 4 MiB, "[cut]" appended).
// The command's standard input is the body's `stdin` (a string; empty when there is none), which is how a terminal's
// answer to a command's question reaches it. The container resolves no name and its only files are the image's, /tmp and the
// profile (joplin_env.py container_script), so a command reaches the app's own profile and nothing else.
// Without a server (NO_SERVER=1, release v0.10.65, whose container runs only this file) every other path answers 404.
const http = require('http');
const url = require('url');
const childProcess = require('child_process');

const LISTEN_PORT = parseInt(process.env.LISTEN_PORT || '8000', 10);
const TARGET_PORT = parseInt(process.env.TARGET_PORT || '41184', 10);
const NO_SERVER = process.env.NO_SERVER === '1';
const MAIN = process.env.MAIN || '';
const CLI_PRELOAD = process.env.CLI_PRELOAD || '';
const CLI_COMMANDS = (process.env.CLI_COMMANDS || '').split(',').filter(Boolean);
const BRIDGE_TOKEN = process.env.BRIDGE_TOKEN || '';
const CLI_TIMEOUT_MS = parseInt(process.env.CLI_TIMEOUT_MS || '120000', 10);
const CLI_MAX_OUTPUT = parseInt(process.env.CLI_MAX_OUTPUT || String(4 * 1024 * 1024), 10);
const CLI_MAX_BODY = 1024 * 1024;
const CLI_PREFIX = '/__cli/';

function reply(res, status, body, type) {
	const text = typeof body === 'string' ? body : JSON.stringify(body);
	res.writeHead(status, { 'Content-Type': type || 'application/json', 'Content-Length': Buffer.byteLength(text) });
	res.end(text);
}

// The command's argument list from the request's body: arrays of strings (numbers and booleans are written as
// strings), no NUL; anything else is refused with a message.
function argumentList(value, what) {
	if (value === undefined || value === null) return { list: [] };
	if (!Array.isArray(value)) return { error: `${what} must be an array of strings` };
	const list = [];
	for (let i = 0; i < value.length; i++) {
		const v = value[i];
		if (typeof v !== 'string' && typeof v !== 'number' && typeof v !== 'boolean') return { error: `${what}[${i}] must be a string` };
		const s = String(v);
		if (s.indexOf('\0') >= 0) return { error: `${what}[${i}] holds a NUL character` };
		list.push(s);
	}
	return { list: list };
}

function runCommand(command, options, args, stdin) {
	return new Promise(resolve => {
		const argv = (CLI_PRELOAD ? ['-r', CLI_PRELOAD] : []).concat([MAIN, '--profile', '/profile', command], options, args);
		let out = '', err = '', outCut = false, errCut = false, timedOut = false, done = false;
		const take = (chunks, add, cut) => {
			if (chunks.length >= CLI_MAX_OUTPUT) return [chunks, true];
			const room = CLI_MAX_OUTPUT - chunks.length;
			return add.length > room ? [chunks + add.slice(0, room), true] : [chunks + add, cut];
		};
		const child = childProcess.spawn('node', argv, { stdio: ['pipe', 'pipe', 'pipe'], env: process.env });
		child.stdout.setEncoding('utf8');
		child.stderr.setEncoding('utf8');
		child.stdout.on('data', d => { const r = take(out, d, outCut); out = r[0]; outCut = r[1]; });
		child.stderr.on('data', d => { const r = take(err, d, errCut); err = r[0]; errCut = r[1]; });
		const finish = (status, extra) => {
			if (done) return;
			done = true;
			clearTimeout(timer);
			resolve(Object.assign({ exit_status: status, stdout: out + (outCut ? '[cut]' : ''), stderr: err + (errCut ? '[cut]' : '') }, extra || {}));
		};
		const timer = setTimeout(() => { timedOut = true; child.kill('SIGKILL'); }, CLI_TIMEOUT_MS);
		child.stdin.on('error', () => {});
		child.stdin.end(stdin);
		child.on('error', e => { err += `spawn: ${e.message}`; finish(null); });
		child.on('close', (code, signal) => finish(timedOut ? null : (code === null ? 128 : code), timedOut ? { error: `timed out after ${CLI_TIMEOUT_MS} ms` } : (signal ? { signal: signal } : {})));
	});
}

let queue = Promise.resolve();  // one command at a time over the profile

function bridge(req, res, command) {
	if (CLI_COMMANDS.indexOf(command) < 0) return reply(res, 404, { error: `no command ${JSON.stringify(command)}` });
	if (req.method !== 'POST') return reply(res, 405, { error: 'POST the JSON {"args": [...], "options": [...], "stdin": "..."}' });
	if (BRIDGE_TOKEN && req.headers['authorization'] !== `Token ${BRIDGE_TOKEN}`) return reply(res, 403, { error: 'Invalid token' });
	const chunks = [];
	let size = 0, tooBig = false;
	req.on('data', d => {
		size += d.length;
		if (size > CLI_MAX_BODY) { tooBig = true; return; }
		chunks.push(d);
	});
	req.on('end', () => {
		if (tooBig) return reply(res, 413, { error: 'the body is over 1 MiB' });
		let body;
		try {
			const text = Buffer.concat(chunks).toString('utf8');
			body = text.trim() ? JSON.parse(text) : {};
		} catch (e) {
			return reply(res, 400, { error: 'the body is not JSON' });
		}
		if (body === null || typeof body !== 'object' || Array.isArray(body)) return reply(res, 400, { error: 'the body must be a JSON object' });
		const args = argumentList(body.args, 'args');
		const options = argumentList(body.options, 'options');
		if (args.error || options.error) return reply(res, 400, { error: args.error || options.error });
		if (body.stdin !== undefined && body.stdin !== null && typeof body.stdin !== 'string') return reply(res, 400, { error: 'stdin must be a string' });
		const stdin = body.stdin || '';
		queue = queue.then(() => runCommand(command, options.list, args.list, stdin)).then(result => {
			reply(res, result.exit_status === 0 ? 200 : (result.error ? 504 : 422), result);
		}).catch(e => reply(res, 500, { error: String(e && e.message || e) }));
	});
}

http.createServer((req, res) => {
	const parsed = url.parse(req.url, true);
	if (parsed.pathname.indexOf(CLI_PREFIX) === 0) {
		let command;
		try { command = decodeURIComponent(parsed.pathname.slice(CLI_PREFIX.length)); } catch (e) { command = ''; }
		return bridge(req, res, command);
	}
	if (NO_SERVER) return reply(res, 404, 'this container runs no server', 'text/plain');
	const auth = req.headers['authorization'];
	const query = Object.assign({}, parsed.query);
	if (auth && !query.token) {
		const m = /^Token\s+(\S+)$/i.exec(auth);
		if (m) query.token = m[1];
	}
	const headers = Object.assign({}, req.headers);
	delete headers['authorization'];
	headers.host = `127.0.0.1:${TARGET_PORT}`;
	const qs = Object.keys(query).map(k => [].concat(query[k]).map(v => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join('&')).filter(Boolean).join('&');
	const upstream = http.request({
		host: '127.0.0.1', port: TARGET_PORT, method: req.method, headers: headers,
		path: parsed.pathname + (qs ? `?${qs}` : ''),
	}, ur => {
		res.writeHead(ur.statusCode, ur.headers);
		ur.pipe(res);
	});
	upstream.on('error', e => {
		res.writeHead(502, { 'Content-Type': 'text/plain' });
		res.end(`upstream: ${e.message}`);
	});
	req.pipe(upstream);
}).listen(LISTEN_PORT, '0.0.0.0');
