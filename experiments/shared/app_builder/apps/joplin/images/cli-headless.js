// Preloaded (`node -r /opt/jp/cli-headless.js main.js ...`) for release v0.10.65's command line, so that the caller can
// see that a command failed. The release's one-shot mode ("dummy GUI") catches the error of a failed command, prints its
// message with console.info and ends normally, so the process exits 0 whether the command worked or not (release
// v1.4.10 exits 1, app-cli/app/app.js start()). This file wraps the application's execCommand: when it throws, the
// process exits 1 at its end. Nothing a command does, and nothing it prints, is changed. (The release's one-shot mode
// also has no selected notebook, so the commands that work in the current notebook, `mknote` among them, fail there:
// that stays as the release has it; api_operations.py lists them as not runnable headless.)
const Module = require('module');
const loadOriginal = Module._load;
let failed = false;

Module._load = function (request) {
	const exported = loadOriginal.apply(this, arguments);
	if (request === './app.js' && exported && typeof exported.app === 'function' && !exported.__headless) {
		exported.__headless = true;
		const proto = Object.getPrototypeOf(exported.app());
		const execCommand = proto.execCommand;
		proto.execCommand = async function (argv) {
			try {
				return await execCommand.call(this, argv);
			} catch (error) {
				failed = true;
				throw error;
			}
		};
	}
	return exported;
};

process.on('exit', () => {
	if (failed && !process.exitCode) process.exitCode = 1;
});
