"""Offline tests of the Immich environment's pieces (no casablanca, no network): what the adapter sends for each kind of
call (v1.105.1's JSON with the API key, v1.6.0_10-dev's JWT, a multipart upload with a labelled image, a DELETE's
JSON body), that an error or a redirect is a refusal, what comes back for JSON, text and a file, the labelled images,
the moment libfaketime is given, the images' names and ports, and the reading of NestJS controllers.

    python3 -I -m unittest discover -s experiments/shared/app_builder/apps/immich/tests -v
"""
from __future__ import annotations

import contextlib
import datetime as dt
import email.message
import hashlib
import io
import json
import sys
import unittest
import urllib.error
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (str(HERE.parent), str(HERE.parents[2])):
    if p not in sys.path:
        sys.path.insert(0, p)
import api_operations as ops  # noqa: E402
import immich_env  # noqa: E402
import media  # noqa: E402
from adapter import ImmichAPI, form_data  # noqa: E402


class _Reply(io.BytesIO):
    def __init__(self, data: bytes, kind: str):
        super().__init__(data)
        self.headers = email.message.Message()
        self.headers["Content-Type"] = kind

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Opener:
    """Records each request and answers `data` as `kind`, or raises `error` (an HTTPError)."""

    def __init__(self, data: bytes = b"", kind: str = "application/json", error: urllib.error.HTTPError | None = None):
        self.data, self.kind, self.error, self.sent = data, kind, error, []

    def open(self, req, timeout=None):  # noqa: ANN001 - urllib's
        self.sent.append(req)
        if self.error is not None:
            raise self.error
        return _Reply(self.data, self.kind)


def api_for(release: str, opener: _Opener) -> ImmichAPI:
    api = ImmichAPI(release, base="http://app")
    api.credential = "secret"
    api.opener = opener
    return api


class AdapterTest(unittest.TestCase):
    def test_1105_write_is_json_with_the_api_key(self):
        o = _Opener(b'{"id": "a1"}')
        answer = api_for("1.105.1", o).call("POST /api/album", {"albumName": "Trip"})
        req = o.sent[0]
        self.assertEqual(answer, {"id": "a1"})
        self.assertEqual((req.get_method(), req.full_url), ("POST", "http://app/api/album"))
        self.assertEqual(json.loads(req.data), {"albumName": "Trip"})
        self.assertEqual(req.get_header("X-api-key"), "secret")
        self.assertIsNone(req.get_header("Authorization"))

    def test_1105_get_arguments_are_the_query_with_booleans_as_the_api_writes_them(self):
        o = _Opener(b"[]")
        api_for("1.105.1", o).call("GET /api/album", {"shared": False})
        self.assertEqual(o.sent[0].full_url, "http://app/api/album?shared=false")
        self.assertIsNone(o.sent[0].data)

    def test_a_delete_carries_its_ids_as_json(self):
        o = _Opener(b"")
        answer = api_for("1.105.1", o).call("DELETE /api/asset", {"ids": ["a1"], "force": False})
        req = o.sent[0]
        self.assertIsNone(answer)
        self.assertEqual(req.get_method(), "DELETE")
        self.assertEqual(json.loads(req.data), {"ids": ["a1"], "force": False})

    def test_160_takes_the_jwt(self):
        o = _Opener(b'{"authStatus": true}')
        api_for("1.6.0_10-dev", o).call("POST /auth/validateToken", {})
        self.assertEqual(o.sent[0].get_header("Authorization"), "Bearer secret")
        self.assertIsNone(o.sent[0].get_header("X-api-key"))

    def _settle(self, release: str, answers: list[str]) -> list[str]:
        """settle() with immich_env.ssh answering the job count from `answers`, one per call; the commands sent."""
        sent, real = [], immich_env.ssh
        immich_env.ssh = lambda command, **_: (sent.append(command), answers.pop(0))[1]
        try:
            api_for(release, _Opener(b"")).settle(timeout=5)
        finally:
            immich_env.ssh = real
        return sent

    def test_1105_settles_when_its_unpaused_bullmq_queues_have_no_job(self):
        sent = self._settle("1.105.1", ["1\n", "0\n"])
        self.assertEqual(len(sent), 2)
        self.assertIn("immich_bull:*:", sent[0])
        self.assertIn("paused", sent[0])  # the paused media queues' jobs are not waited for
        self.assertIn(f"{immich_env.release('1.105.1').key}-redis", sent[0])

    def test_1105_pauses_the_media_queues_at_every_start(self):
        r = immich_env.release("1.105.1")
        fns = immich_env.functions(r)
        self.assertIn("pause_media", fns.split("run_app()")[1])  # run_app ends with it
        for q in immich_env.PAUSED_QUEUES:
            self.assertIn(q, fns)
        self.assertNotIn("backgroundTask", " ".join(immich_env.PAUSED_QUEUES))
        self.assertIn("INTERNAL_MICROSERVICES=true", immich_env.app_env(r))
        self.assertIn("pause_media() { return 0; }", immich_env.functions(immich_env.release("1.6.0_10-dev")))

    def test_1105_pauses_after_the_apps_own_start_resumed_and_checks_every_flag(self):
        r = immich_env.release("1.105.1")
        pause = immich_env.functions(r).split("pause_media() {")[1].split("\n}")[0]
        self.assertIn("docker inspect -f '{{.State.StartedAt}}'", pause)
        self.assertLess(pause.index("Immich Microservices is listening"), pause.index("/jobs/$q"))
        self.assertIn('redis-cli HGET "immich_bull:$q:meta" paused', pause)
        self.assertIn("return 1", pause)  # a queue that stays unpaused fails the start

    def test_160_settles_when_no_bull_queue_has_a_job_waiting_or_running(self):
        sent = self._settle("1.6.0_10-dev", ["2\n", "1\n", "0\n"])
        self.assertEqual(len(sent), 3)
        self.assertIn("redis-cli EVAL", sent[0])
        self.assertIn("bull:*:", sent[0])
        self.assertIn(f"{immich_env.release('1.6.0_10-dev').key}-redis", sent[0])

    def test_an_upload_is_multipart_with_the_labelled_image(self):
        o = _Opener(b'{"id": "x", "duplicate": false}')
        api_for("1.105.1", o).call("POST /api/asset/upload", {"assetData": {"$jpeg": "beach"}, "deviceId": "d1",
                                                               "isFavorite": False})
        req = o.sent[0]
        kind = req.get_header("Content-type")
        self.assertTrue(kind.startswith("multipart/form-data; boundary="))
        body = req.data
        self.assertIn(b'name="assetData"; filename="beach.jpg"', body)
        self.assertIn(media.jpeg("beach"), body)
        self.assertIn(b'name="isFavorite"\r\n\r\nfalse\r\n', body)
        self.assertTrue(body.endswith(f"--{kind.split('boundary=')[1]}--\r\n".encode()))

    def test_form_data_takes_a_given_file_and_lists(self):
        body = form_data({"f": {"$file": "a.bin", "$base64": "AAE="}, "ids": ["1", "2"]}, "B")
        self.assertIn(b'filename="a.bin"\r\nContent-Type: application/octet-stream\r\n\r\n\x00\x01\r\n', body)
        self.assertEqual(body.count(b'name="ids"'), 2)

    def test_an_error_answer_is_a_refusal_with_its_body(self):
        err = urllib.error.HTTPError("http://app/x", 400, "Bad", email.message.Message(),
                                     io.BytesIO(b'{"message": ["albumName should not be empty"]}'))
        with self.assertRaisesRegex(RuntimeError, r"HTTP 400 .*albumName"):
            api_for("1.105.1", _Opener(error=err)).call("POST /api/album", {})

    def test_a_redirect_is_a_refusal(self):
        headers = email.message.Message()
        headers["Location"] = "/somewhere"
        err = urllib.error.HTTPError("http://app/x", 302, "Found", headers, io.BytesIO(b""))
        with self.assertRaisesRegex(RuntimeError, r"HTTP 302 to /somewhere"):
            api_for("1.105.1", _Opener(error=err)).call("GET /api/album", None)

    def test_a_file_answer_is_its_size_and_checksum(self):
        data = media.jpeg("x")
        answer = api_for("1.105.1", _Opener(data, "image/jpeg")).call("GET /api/asset/file/a1", None)
        self.assertEqual(answer, {"$bytes": len(data), "sha1": hashlib.sha1(data).hexdigest(), "type": "image/jpeg"})

    def test_text_that_is_not_json_comes_back_as_text(self):
        self.assertEqual(api_for("1.6.0_10-dev", _Opener(b"ok", "text/html")).call("GET /server-info/ping"), "ok")


class MediaTest(unittest.TestCase):
    def test_labelled_images_are_jpegs_of_their_own(self):
        a, b = media.jpeg("one"), media.jpeg("two")
        for d in (a, b):
            self.assertEqual(d[:4], b"\xff\xd8\xff\xe0")
            self.assertEqual(d[-2:], b"\xff\xd9")
        self.assertNotEqual(hashlib.sha1(a).digest(), hashlib.sha1(b).digest())
        self.assertEqual(a, media.jpeg("one"))
        self.assertIn(b"\xff\xfe\x00\x05one", a)


class EnvTest(unittest.TestCase):
    def test_the_moment_is_the_wall_time_in_utc(self):
        seoul = dt.timezone(dt.timedelta(hours=9))
        self.assertEqual(immich_env.moment_text(dt.datetime(2026, 11, 20, 19, 0, tzinfo=seoul)), "2026-11-20 10:00:00")
        with self.assertRaises(SystemExit):
            immich_env.moment_text(dt.datetime(2026, 11, 20, 10, 0))

    def test_each_release_has_its_own_images_and_ports(self):
        a, b = immich_env.release("1.105.1"), immich_env.release("1.6.0_10-dev")
        names = {a.image("app"), a.image("db"), b.image("app"), b.image("db")}
        self.assertEqual(len(names), 4)
        self.assertEqual(a.image("app"), immich_env.release("1.105.1").image("app"))
        self.assertEqual(len({a.db_port, b.db_port, a.app_port, b.app_port}), 4)
        self.assertEqual(a.secrets, "~/.cache/immich-1.105.1")
        self.assertEqual((a.health, b.health), ("/api/server-info/ping", "/server-info/ping"))

    def test_1105s_own_app_keeps_libfaketime_and_machine_learnings_default(self):
        """start.sh replaces LD_PRELOAD, so the app gets libfaketime through /etc/ld.so.preload; and it runs with
        machine learning on, the release's default. An environment made from it under another key is left as it was."""
        import dataclasses  # noqa: PLC0415
        r = immich_env.release("1.105.1")
        run_app = immich_env.functions(r)
        self.assertIn('-v "$S/ld.so.preload":/etc/ld.so.preload:ro', run_app)
        self.assertIn(f'printf "%s\\n" {immich_env.LIBFAKETIME} > "$S/ld.so.preload"', run_app)
        env = immich_env.app_env(r)
        self.assertTrue(env.endswith("-e IMMICH_MACHINE_LEARNING_ENABLED=true"), env)
        other = dataclasses.replace(r, key="ssim1105")
        self.assertNotIn("ld.so.preload", immich_env.functions(other))
        self.assertIn("-e IMMICH_MACHINE_LEARNING_ENABLED=false", immich_env.app_env(other))
        self.assertNotIn("IMMICH_MACHINE_LEARNING_ENABLED=true", immich_env.app_env(other))
        self.assertNotIn("ld.so.preload", immich_env.functions(immich_env.release("1.6.0_10-dev")))

    def test_1105_runs_the_machine_learning_service_on_its_network_only(self):
        r = immich_env.release("1.105.1")
        line = immich_env.ml_container(r)
        self.assertIn(f"--network {r.key}-net --network-alias immich-machine-learning", line)
        self.assertIn("MACHINE_LEARNING_HOST=0.0.0.0", line)
        # the model is loaded at the start and stays loaded, so a request never waits for a fresh worker's load
        self.assertIn(f"-e MACHINE_LEARNING_MODEL_TTL=0 -e MACHINE_LEARNING_PRELOAD__CLIP={immich_env.CLIP_MODEL}", line)
        self.assertIn(f"-v {immich_env.ML_CACHE}:/cache:ro {immich_env.ML_IMAGE}", line)
        self.assertNotIn(" -p ", line)  # no port on the host
        self.assertIn(line, immich_env.up_script(r))
        self.assertEqual(immich_env.ml_container(immich_env.release("1.6.0_10-dev")), "")

    def test_1105_database_has_pl_python_for_the_ports_encode_text(self):
        self.assertIn("CREATE EXTENSION IF NOT EXISTS plpython3u;",
                      immich_env.extensions_sql(immich_env.release("1.105.1")))
        self.assertNotIn("plpython3u", immich_env.extensions_sql(immich_env.release("1.6.0_10-dev")))
        dockerfile = (immich_env.HERE / "images" / "1.105.1" / "Dockerfile.db").read_text(encoding="utf-8")
        self.assertIn('"postgresql-plpython3-16=$PG_VERSION"', dockerfile)
        self.assertLess(dockerfile.index("plpython3"), dockerfile.index("ENV LD_PRELOAD"))

    def test_the_ml_cache_gets_the_model_once_and_its_merges_as_strings(self):
        import tempfile  # noqa: PLC0415
        import types  # noqa: PLC0415
        fetched = []

        def fake_download(repo, *, cache_dir, local_dir, local_dir_use_symlinks, ignore_patterns):
            fetched.append((repo, ignore_patterns))
            textual = Path(local_dir) / "textual"
            textual.mkdir(parents=True)
            (textual / "model.onnx").write_bytes(b"onnx")
            (textual / "tokenizer.json").write_text(json.dumps({"model": {"merges": [["t", "h"], ["th", "e"]]}}))

        real_hub, real_argv = sys.modules.get("huggingface_hub"), sys.argv
        sys.modules["huggingface_hub"] = types.SimpleNamespace(snapshot_download=fake_download)
        try:
            with tempfile.TemporaryDirectory() as root:
                for _ in range(2):
                    sys.argv = ["-", root, "M"]
                    with contextlib.redirect_stdout(io.StringIO()):
                        exec(immich_env.ML_CACHE_PREPARE, {})  # noqa: S102 - the script the container runs
                tok = json.loads((Path(root) / "clip" / "M" / "textual" / "tokenizer.json").read_text())
        finally:
            sys.argv = real_argv
            if real_hub is None:
                del sys.modules["huggingface_hub"]
            else:
                sys.modules["huggingface_hub"] = real_hub
        self.assertEqual(fetched, [("immich-app/M", ["*.armnn"])])  # the second run finds the model there
        self.assertEqual(tok["model"]["merges"], ["t h", "th e"])

    def test_down_removes_the_service_and_the_containers_volumes_but_keeps_the_model(self):
        sent = []
        real = immich_env.ssh
        immich_env.ssh = lambda cmd, stdin=None, timeout=1800: sent.append(stdin) or "down"
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                immich_env.down(immich_env.release("1.105.1"))
        finally:
            immich_env.ssh = real
        self.assertIn("docker rm -f -v im1105-app im1105-db im1105-redis im1105-ml", sent[0])
        self.assertNotIn(immich_env.ML_CACHE, sent[0])

    def test_step_2s_scratch_server_is_the_release_database_on_its_network_and_loopback(self):
        sent = []
        real = immich_env.ssh
        immich_env.ssh = lambda cmd, stdin=None, timeout=1800: sent.append(stdin or cmd) or "ok"
        r = immich_env.release("1.105.1")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(immich_env.main("1.105.1", ["pg_env.py", "scratch", "45123"]), 0)
                immich_env.main("1.105.1", ["pg_env.py", "scratch-down", "45123"])
        finally:
            immich_env.ssh = real
        self.assertIn(f"--network {r.key}-net -e POSTGRES_HOST_AUTH_METHOD=trust", sent[0])
        self.assertIn(f"-p 127.0.0.1:45123:5432 {r.image('db')} postgres {immich_env.db_flags(r)}", sent[0])
        self.assertIn(f"docker stop {r.key}-scratch-45123", sent[1])

    def test_the_seed_photos_are_distinct_and_made_once(self):
        labels = [label for _, label, _ in immich_env.SEED]
        self.assertEqual(len(labels), len(set(labels)))  # Immich refuses the same bytes twice
        self.assertEqual({w for w, _, _ in immich_env.SEED}, {"person", "other"})
        asked = []
        real = immich_env.ssh
        immich_env.ssh = lambda cmd, stdin=None, timeout=1800: asked.append(cmd) or "3\n"
        try:
            immich_env.seed(immich_env.release("1.105.1"))  # assets already there: nothing is uploaded
        finally:
            immich_env.ssh = real
        self.assertEqual(len(asked), 1)

    def test_the_person_id_is_a_v4_uuid(self):
        self.assertRegex(immich_env.PERSON_ID, r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
        for tag in immich_env.RELEASES:
            self.assertEqual(immich_env.release(tag).app_json["deploy"]["users"], [immich_env.PERSON_ID])


CONTROLLER = """import { Body, Controller, Delete, Get, Param, Post } from '@nestjs/common';

@ApiTags('Album')
@Controller('album')
export class AlbumController {
  constructor(private service: AlbumService) {}

  @Get()
  @Authenticated()
  getAllAlbums(@Auth() auth: AuthDto, @Query() query: GetAlbumsDto): Promise<AlbumResponseDto[]> {
    return this.service.getAll(auth, query);
  }

  @Patch(':id')
  @Authenticated({ admin: true })
  updateAlbumInfo(
    @Auth() auth: AuthDto,
    @Param() { id }: UUIDParamDto,
    @Body() dto: UpdateAlbumDto,
  ): Promise<AlbumResponseDto> {
    return this.service.update(auth, id, dto);
  }

  @ApiHeader({
    name: 'x-checksum',
    required: false,
  })
  @Post('upload')
  @Authenticated({ sharedLink: true })
  async uploadFile(@Body() dto: CreateAssetDto): Promise<{ id: string }> {
    const x = { a: 1 };
    return this.service.upload(dto, x);
  }
}
"""


class OperationsTest(unittest.TestCase):
    def members(self):
        cls = ops.braced(CONTROLLER, CONTROLLER.index("export class"))
        return ops.class_body_members(cls)

    def test_members_are_found_past_destructuring_and_an_empty_constructor(self):
        names = [n for _, n, _ in self.members()]
        self.assertEqual(names, ["constructor", "getAllAlbums", "updateAlbumInfo", "uploadFile"])
        text = dict((n, s) for _, n, s in self.members())
        self.assertTrue(text["updateAlbumInfo"].rstrip().endswith("}"))
        self.assertIn("this.service.update(auth, id, dto)", text["updateAlbumInfo"])
        self.assertIn("return this.service.upload(dto, x);", text["uploadFile"])

    def test_decorators_span_lines_and_give_the_route_and_who_may_call_it(self):
        found = {n: d for d, n, _ in self.members()}
        self.assertEqual(ops.auth_of(found["getAllAlbums"], False), "user")
        self.assertEqual(ops.auth_of(found["updateAlbumInfo"], False), "admin")
        self.assertEqual(ops.auth_of(found["uploadFile"], False), "user or shared link")
        self.assertIn("@ApiHeader({ name: 'x-checksum', required: false, })", found["uploadFile"])
        self.assertEqual(ops.auth_of(["@Get()"], True), "user")
        self.assertEqual(ops.auth_of(["@UseGuards(JwtAuthGuard)", "@Post('/validateToken')"], False), "user")
        self.assertEqual(ops.auth_of(["@Get()"], False), "public")

    def test_the_dtos_and_service_calls_of_a_method(self):
        text = {n: s for _, n, s in self.members()}
        self.assertEqual(ops.dto_names(text["updateAlbumInfo"], "updateAlbumInfo"),
                         [("param", "UUIDParamDto"), ("body", "UpdateAlbumDto")])
        self.assertEqual(ops.dto_names(text["getAllAlbums"], "getAllAlbums"), [("query", "GetAlbumsDto")])
        self.assertEqual(ops.service_calls(text["getAllAlbums"] + text["getAllAlbums"], {"service": "AlbumService"}),
                         [("AlbumService", "getAll")])

    def test_paths(self):
        self.assertEqual(ops.path_of("api", "album", ":id/user/:userId"), "/api/album/{id}/user/{userId}")
        self.assertEqual(ops.path_of("", "asset", "/assetById/:assetId"), "/asset/assetById/{assetId}")
        self.assertEqual(ops.path_of("api", "album", ""), "/api/album")

    def test_spec_fields_resolve_enums_and_mark_a_form(self):
        spec = {"components": {"schemas": {
            "CreateTagDto": {"type": "object", "required": ["name", "type"],
                             "properties": {"name": {"type": "string"}, "type": {"$ref": "#/components/schemas/TagTypeEnum"}}},
            "TagTypeEnum": {"type": "string", "enum": ["OBJECT", "FACE", "CUSTOM"]}}}}
        op = {"parameters": [{"name": "id", "in": "path", "required": True, "schema": {"type": "string", "format": "uuid"}}],
              "requestBody": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/CreateTagDto"}}}}}
        fields = ops.spec_fields(spec, op)
        self.assertEqual(fields[0], {"name": "id", "in": "path", "required": True, "type": "string", "format": "uuid"})
        self.assertEqual(fields[2], {"name": "type", "in": "body", "required": True, "type": "string",
                                     "enum": ["OBJECT", "FACE", "CUSTOM"]})
        text = ops.fields_text(fields)
        self.assertIn("type: in the body; string; one of OBJECT, FACE, CUSTOM; required", text)

    def test_every_named_read_post_is_a_post_of_its_release(self):
        for tag, named in ops.READ_POSTS.items():
            self.assertIn(tag, immich_env.RELEASES)
            for (stem, method), why in named.items():
                self.assertTrue(stem and method and why)


if __name__ == "__main__":
    unittest.main()
