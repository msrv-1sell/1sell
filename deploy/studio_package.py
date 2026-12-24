"""Local import/build for an independently pinned Studio Pro release."""

import datetime as dt
import gzip
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile


LIMIT = 32 * 1024**2
NAME = "@1sell/studio-pro"
OWNER_CHECK_SHA256 = "2e38aa6aa7b3c3275e8feb438574f7409421bb5660ac619b20a166c7c29dd611"
DIGEST = r"[0-9a-f]{64}"
VERSION = r"v?(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}"
FIELDS = {"release_id", "asset_id", "version", "name", "size", "published_at", "asset_created_at", "commit_sha", "sha256"}
BINDING = {"schema", "product_id", "publisher_id", "seller_id", "repo_id", "github_repository_id", "release"}
PATCH_PATHS = {"components/PrivateStudio.tsx", "components/StoreAppearance.tsx", "lib/cart_context.tsx",
               "lib/store-appearance.ts", "pages/_app.tsx", "pages/api/appearance.ts"}
NOTICES = {"docs/notices/" + p + "-LICENSE.md" for p in ("react-19.3.1", "react-dom-19.3.1", "scheduler-0.28.0",
                                                         "zod-4.6.7", "storefront-overlay-2f01aeb")}
FIXED = {"package.json", "tsconfig.json", "studio.css", "README.md", "AGENTS.md", "scripts/build.mjs",
         "schema/studio-design-v1.schema.json", "overlay/storefront.patch", "dist/index.js", "dist/index.d.ts",
         "src/index.ts", "docs/licensing.md"} | NOTICES
PATHS = r"(?:src/[\w./-]+\.tsx?|dist/[\w./-]+\.(?:js|d\.ts)|scripts/[\w-]+\.mjs|preview/app\.tsx|(?:schema|examples|preview)/[\w./-]+\.json|examples/agent-task\.md|docs/[\w./-]+\.md)"
GIT_ENV = {"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0"}


class Invalid(ValueError):
    pass


def need(ok, message):
    if not ok:
        raise Invalid(message)


def hash_bytes(data):
    return hashlib.sha256(data).hexdigest()


def read(path, limit=LIMIT):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
        info = os.fstat(stream.fileno())
        need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit, "Unsafe Studio input file.")
        data = stream.read(limit + 1)
    need(len(data) == info.st_size, "Studio input changed while reading.")
    return data


def json_object(data):
    def unique(pairs):
        obj = dict(pairs)
        need(len(obj) == len(pairs), "Duplicate Studio JSON field.")
        return obj
    value = json.loads(data, object_pairs_hook=unique)
    need(isinstance(value, dict), "Expected a Studio JSON object.")
    return value


def instant(value):
    need(isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z", value),
         "Invalid Studio release time.")
    return dt.datetime.fromisoformat(value)


def verified(archive, pin_path, pin_sha, release_path, release_sha):
    raw, pin_data = read(archive), read(pin_path, 16384)
    need(hash_bytes(pin_data) == pin_sha, "Studio pin checksum mismatch.")
    release_data = read(release_path, 16384)
    need(hash_bytes(release_data) == release_sha, "Studio release evidence checksum mismatch.")
    pin, observed = json_object(pin_data), json_object(release_data)
    need(pin.keys() == observed.keys() == BINDING and pin["schema"] == "1sell-studio-release-v1"
         and pin["product_id"] == "storefront.studio-pro", "Invalid Studio publisher or product binding.")
    for key in BINDING - {"release"}:
        need(type(pin[key]) is type(observed[key]) and pin[key] == observed[key], "Studio release binding mismatch.")
    need(isinstance(pin["publisher_id"], str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", pin["publisher_id"]),
         "Invalid Studio publisher.")
    row, evidence = pin["release"], observed["release"]
    need(isinstance(row, dict) and isinstance(evidence, dict) and row.keys() == FIELDS|{"verified_at", "available_at"}
         and evidence.keys() == FIELDS, "Invalid Studio release metadata.")
    for key in FIELDS:
        need(type(row[key]) is type(evidence[key]) and row[key] == evidence[key], "Studio release evidence mismatch.")
    for obj, keys in ((pin, ("seller_id", "repo_id", "github_repository_id")), (row, ("release_id", "asset_id", "size"))):
        need(all(type(obj[k]) is int and 0 < obj[k] < 2**63 for k in keys), "Invalid Studio release identifier.")
    need(isinstance(row["version"], str) and re.fullmatch(VERSION, row["version"])
         and isinstance(row["commit_sha"], str) and re.fullmatch(r"[a-f0-9]{40}", row["commit_sha"])
         and row["name"] == archive.name and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,122}\.tgz", archive.name)
         and row["sha256"] == hash_bytes(raw) and row["size"] == len(raw), "Studio archive does not match the release.")
    need(max(instant(row[k]) for k in ("published_at", "asset_created_at")) <= instant(row["verified_at"])
         == instant(row["available_at"]) <= dt.datetime.now(dt.timezone.utc), "Studio release is unavailable.")
    return raw, pin


def unpack(raw, version):
    files = {}
    seen = set()
    count = size = 0
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        expanded = stream.read(LIMIT + 1)
    need(len(expanded) <= LIMIT, "Studio archive exceeds the expanded size limit.")
    with tarfile.open(fileobj=io.BytesIO(expanded), mode="r:") as archive:
        for member in archive:
            count += 1
            name = member.name
            parts = name.split("/")
            need(count <= 512 and len(name) < 250 and parts[0] == "package" and "\\" not in name
                 and all(p and not p.startswith(".") and p != "node_modules" for p in parts)
                 and name.casefold() not in seen and not member.sparse and not member.mode & 0o7000,
                 "Unsafe Studio archive entry.")
            seen.add(name.casefold())
            if member.isdir():
                continue
            size += member.size
            name = "/".join(parts[1:])
            need(member.isfile() and size <= LIMIT and member.size <= 8 * 1024**2
                 and (name in FIXED or re.fullmatch(PATHS, name, re.ASCII)), "Unexpected Studio archive content.")
            files[name] = archive.extractfile(member).read()
    need(FIXED <= files.keys() and {n for n in files if n.startswith("docs/notices/")} == NOTICES,
         "Incomplete Studio package or licence notices.")
    pkg = json_object(files["package.json"])
    need(pkg.get("name") == NAME and pkg.get("version") == version and pkg.get("private") is True
         and pkg.get("type") == "module" and pkg.get("exports") == {
             ".": {"types": "./dist/index.d.ts", "import": "./dist/index.js"},
             "./styles.css": "./studio.css", "./schema": "./schema/studio-design-v1.schema.json"}
         and pkg.get("dependencies") == {"zod": "4.6.7"}
         and set(pkg.get("peerDependencies", {})) == {"react", "react-dom"}
         and set(pkg.get("scripts", {})) <= {"build", "validate", "test", "preview"}
         and pkg.get("scripts", {}).get("build") == "node scripts/build.mjs", "Unexpected Studio package metadata.")
    return files, {k: pkg[k] for k in ("name", "version", "private", "type", "exports", "dependencies", "peerDependencies")}


def materialize(root, files):
    for name, data in files.items():
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("xb") as stream:
            stream.write(data)


def apply_overlay(root, patch):
    need(not re.search(rb"[\x00\r]|^(?:deleted file|old mode|new mode|rename |copy |GIT binary|new file mode (?!100644))", patch, re.M),
         "Unsupported Studio integration patch.")
    command = ["git", "apply", "--no-index", "--whitespace=error-all"]
    result = subprocess.run([*command, "--numstat", "-z"], cwd=root, env=GIT_ENV, input=patch,
                            capture_output=True, timeout=30)
    names = []
    for line in result.stdout.split(b"\0")[:-1]:
        fields = line.split(b"\t")
        need(len(fields) == 3 and fields[0].isdigit() and fields[1].isdigit(), "Invalid Studio patch entry.")
        names.append(fields[2].decode("ascii"))
    need(result.returncode == 0 and len(names) == len(PATCH_PATHS) and set(names) == PATCH_PATHS,
         "Unexpected Studio integration paths.")
    for args in (["--check"], []):
        result = subprocess.run([*command, *args], cwd=root, env=GIT_ENV, input=patch, capture_output=True, timeout=30)
        need(result.returncode == 0, "Studio integration patch is incompatible with the installed storefront.")


def locked_dependencies(modules, source):
    need(modules.name == "node_modules" and modules.resolve(strict=True) == modules and modules.is_dir(),
         "Provide absolute, freshly installed public node_modules.")
    desired = json_object(read(source / "package-lock.json"))["packages"]
    actual = json_object(read(modules / ".package-lock.json"))["packages"]
    need(all(k in desired and all(v.get(field) == desired[k].get(field) for field in ("version", "integrity"))
             for k, v in actual.items()), "Studio build dependency lock mismatch.")
    top = set()
    for package in modules.iterdir():
        if package.name.startswith("."):
            continue
        need(not package.is_symlink() and package.is_dir() and package.name != "@1sell", "Unsafe build dependency.")
        for item in package.iterdir() if package.name.startswith("@") else (package,):
            need(item.is_dir() and not item.is_symlink(), "Unsafe build dependency.")
            top.add("node_modules/" + item.relative_to(modules).as_posix())
    need(top == {key for key in actual if key.count("node_modules/") == 1}, "Unlisted build dependency.")
    need(all("node_modules/" + name in top for name in ("next", "react", "react-dom", "esbuild", "typescript", "zod")),
         "Studio build requires the pinned development dependencies.")


def sandbox(folder, node, modules, *args):
    command = ["bwrap", "--unshare-all", "--unshare-user", "--disable-userns", "--die-with-parent", "--new-session", "--clearenv",
               "--cap-drop", "ALL", "--ro-bind", "/usr/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu",
               "--ro-bind", "/usr/lib64", "/usr/lib64", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
               "--ro-bind", str(node), "/bin/node", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
               "--setenv", "PATH", "/bin", "--setenv", "HOME", "/tmp", "--setenv", "TZ", "UTC",
               "--setenv", "NEXT_TELEMETRY_DISABLED", "1", "--setenv", "CIRCLE_NODE_TOTAL", "2",
               "--setenv", "RAYON_NUM_THREADS", "2", "--setenv", "NODE_OPTIONS", "--max-old-space-size=2048",
               "--bind", str(folder), "/app", "--chdir", "/app"]
    for item in sorted(modules.iterdir()):
        if not item.name.startswith("."):
            need(re.fullmatch(r"@?[A-Za-z0-9._-]+", item.name), "Unsupported build dependency name.")
            command.extend(("--ro-bind", str(item), "/app/node_modules/" + item.name))
    result = subprocess.run([*command, "--", "/bin/node", *args], env=GIT_ENV, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=900)
    need(result.returncode == 0, "The isolated Studio build failed. Check the pinned dependencies and sandbox.")


def defer_studio(app, node, modules, version):
    # Only the reviewed integration shape is adapted in the local build tree.
    # The original archive and its editable project remain unchanged.
    def replace_once(data, before, after):
        need(data.count(before) == 1, "The storefront integration cannot use the deferred Studio adapter.")
        return data.replace(before, after)

    entry = app / "pages/_app.tsx"
    renderer = app / "components/PrivateStudio.tsx"
    appearance = app / "components/StoreAppearance.tsx"
    app_text = replace_once(read(entry), b'import "@1sell/studio-pro/styles.css";\n', b'')
    app_text = replace_once(app_text, b'import PrivateStudio from "../components/PrivateStudio";',
                            b'import StudioGate from "../components/StudioGate";')
    app_text = replace_once(app_text, b'<PrivateStudio>',
                            b'<StudioGate releaseVersion={' + json.dumps(version).encode() + b'}>')
    app_text = replace_once(app_text, b'</PrivateStudio>', b'</StudioGate>')
    renderer_text = b"import sheet from './StudioStyle';\n" + replace_once(
        read(renderer), b'<Head>', b'<style data-studio-sheet>{sheet}</style><Head>')
    appearance_text = read(appearance)
    need(b'export const usePublishedAppearance = () => useContext(AppearanceContext);' in appearance_text
         and b'BaseStoreAppearance' not in appearance_text, "Unsupported Studio appearance provider.")
    sandbox(app, node, modules, "-e", r"""
const fs = require('node:fs');
const css = fs.readFileSync('node_modules/@1sell/studio-pro/studio.css', 'utf8');
const minify = require('next/dist/compiled/cssnano-simple');
const compiled = require('postcss')([minify()]).process(css, {from: undefined, map: false}).css;
fs.writeFileSync('components/StudioStyle.ts', 'export default ' + JSON.stringify(compiled), {flag: 'wx'});
""")
    materialize(app, {"components/StudioGate.tsx": read(Path(__file__).with_name("StudioGate.tsx"))})
    entry.write_bytes(app_text)
    renderer.write_bytes(renderer_text)
    appearance.write_bytes(appearance_text + b"""
export function BaseStoreAppearance({ children }: { children: ReactNode }) {
  const appearance = useContext(AppearanceContext);
  return <AppearanceContext.Provider value={{ ...appearance, layout: 'standard', studio_design: undefined }}>
    {children}
  </AppearanceContext.Provider>;
}
""")


def check_deferred_chunks(build):
    manifest = json_object(read(build / "build-manifest.json"))
    pages = manifest.get("pages", {})
    need(pages.get("/_app"), "Missing storefront entry points.")
    eager = {chunk for chunks in pages.values() for chunk in chunks}
    for key in ("polyfillFiles", "rootMainFiles", "lowPriorityFiles"):
        eager.update(manifest.get(key, ()))
    styles = b"data-studio-sheet"
    found = False
    for path in (build / "static").rglob("*"):
        if path.suffix not in {".js", ".css"} or not path.is_file():
            continue
        data = read(path, 128 * 1024**2)
        if any(marker in data for marker in (styles, b"studio-hero", b"--studio-paper")):
            need(path.suffix == ".js" and path.relative_to(build).as_posix() not in eager,
                 "Studio must remain in deferred client chunks.")
            found = found or styles in data
    need(found, "Missing deferred Studio styles.")


def local_files(folder):
    sources = {}
    need((folder / "src").is_dir() and not (folder / "src").is_symlink(), "Missing Studio edit sources.")
    for item in (folder / "src").rglob("*"):
        name = item.relative_to(folder).as_posix()
        need(not item.is_symlink(), "Unexpected link in Studio changes.")
        if not item.is_dir():
            need(re.fullmatch(r"src/[\w./-]+\.tsx?", name, re.ASCII), "Use only TypeScript and studio.css for local changes.")
            sources[name] = read(item, 8 * 1024**2)
    need("src/index.ts" in sources, "Missing Studio entry point.")
    sources["studio.css"] = read(folder / "studio.css", 8 * 1024**2)
    return sources


def next_runtime(source, target):
    need((source / "BUILD_ID").is_file() and not source.is_symlink(), "Missing Studio runtime build.")
    for item in source.rglob("*"):
        name = item.relative_to(source).as_posix()
        if PurePosixPath(name).parts[0] in {"cache", "types", "diagnostics", "trace", "trace-build"} or name.endswith((".map", ".nft.json")):
            continue
        out = target / name
        if item.is_symlink():
            alias = re.fullmatch(r"node_modules/(zod|swr|cross-fetch|@sentry/nextjs|@1sell/studio-pro)-[0-9a-f]{16}", name)
            link = os.readlink(item)
            need(alias and link == "../" * (1 + name.count("/")) + "node_modules/" + alias[1], "Unexpected runtime link.")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.symlink_to(link)
        elif not item.is_dir():
            data = read(item, 128 * 1024**2)
            need(not name.endswith((".ts", ".tsx", ".md", ".tgz")) and b"sourceMappingURL=data:" not in data
                 and not (name.startswith("static/") and b"sourceMappingURL=" in data),
                 "Source material in the Studio runtime.")
            materialize(target, {name: data})


def runtime_digest(folder):
    need(folder.is_dir() and not folder.is_symlink(), "Missing Studio runtime.")
    entries = {}
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        if path.is_symlink():
            entries[name] = {"link": os.readlink(path)}
        elif not path.is_dir():
            entries[name] = {"file": hash_bytes(read(path, 128 * 1024**2))}
    need(".next/BUILD_ID" in entries and "studio-pro/dist/index.js" in entries, "Incomplete Studio runtime.")
    return hash_bytes(json.dumps(entries, sort_keys=True).encode())


def build(root, app, modules, package_bytes, version, edited):
    locked_dependencies(modules, app)
    node = Path(shutil.which("node") or "/missing").resolve()
    need(subprocess.check_output([node, "--version"], timeout=10).startswith(b"v24."), "Node 24 is required.")
    files, metadata = unpack(package_bytes, version)
    apply_overlay(app, files["overlay/storefront.patch"])
    with tempfile.TemporaryDirectory(dir=root) as work:
        module = Path(work) / "module"
        source = {n: b for n, b in files.items() if not n.startswith("dist/")}
        if edited:
            source = {n: b for n, b in source.items() if not n.startswith("src/")} | local_files(edited)
        materialize(module, source)
        sandbox(module, node, modules, "scripts/build.mjs")
        built = {"dist/" + f.relative_to(module / "dist").as_posix(): read(f) for f in (module / "dist").rglob("*") if not f.is_dir()}
        need(built.keys() == {n for n in files if n.startswith("dist/")} and "dist/index.js" in built,
             "Unexpected Studio compiled files.")
        if not edited:
            need(all(files[n] == data for n, data in built.items()), "Studio source build differs from the accepted package.")
        need(not any(b"sourceMappingURL=" in data for data in built.values()), "Unexpected Studio source maps.")
        runtime = {n: b for n, b in built.items() if n != "dist/preview.js"}
        runtime.update({n: source[n] for n in ("studio.css", "schema/studio-design-v1.schema.json")})
        runtime.update({n: files[n] for n in NOTICES})
        runtime["package.json"] = json.dumps(metadata, sort_keys=True).encode()
        materialize(app / "node_modules" / NAME, runtime)
        defer_studio(app, node, modules, version)
        sandbox(app, node, modules, "node_modules/next/dist/bin/next", "build")
        check_deferred_chunks(app / ".next")
        output = root / "runtime"
        next_runtime(app / ".next", output / ".next")
        materialize(output / "studio-pro", runtime)
        (output / ".next/cache").mkdir()
        probe = Path(work) / "probe"
        shutil.copytree(output / ".next", probe / ".next", symlinks=True)
        materialize(probe, {name: read(app / name) for name in ("package.json", "next.config.js")})
        shutil.copytree(output / "studio-pro", probe / "node_modules" / NAME)
        sandbox(probe, node, modules, "-e", PROBE, version)
        # The storefront container uses a different UID. Only the exact runtime is mounted.
        for path in [output, *output.rglob("*")]:
            if not path.is_symlink():
                path.chmod(0o755 if path.is_dir() else 0o644)


PROBE = r"""
const assert = require('node:assert/strict');
const http = require('node:http');
process.env.NODE_ENV = 'production';
const listen = async handler => {
  const server = http.createServer(handler);
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  return 'http://127.0.0.1:' + server.address().port;
};
async function check() {
  const {STUDIO_RELEASE_VERSION, createStudioStarter} = await import('@1sell/studio-pro');
  assert.equal(STUDIO_RELEASE_VERSION, process.argv[1]);
  const design = createStudioStarter('outdoor', [{id: 'synthetic'}]);
  const appearance = {version: 'synthetic', layout: 'editorial', studio_design: design,
    settings: {storefront_id: 'studio-pro', storefront_version: STUDIO_RELEASE_VERSION}};
  let upstream;
  process.env.CORE_API_BASE_URL = await listen((req, res) => {
    res.setHeader('content-type', 'application/json');
    if (req.url !== '/api/v1/meta/appearance' || !upstream) res.statusCode = 503;
    res.end(JSON.stringify(upstream || {}));
  }) + '/api/v1';
  const app = require('next')({dev: false, hostname: '127.0.0.1', port: 0});
  await app.prepare();
  const origin = await listen(app.getRequestHandler());
  const get = path => fetch(origin + path, {signal: AbortSignal.timeout(10000), redirect: 'error'});
  assert.equal((await get('/')).status, 200);
  assert.equal((await get('/api/appearance')).status, 503);
  upstream = appearance;
  const enabled = await get('/api/appearance');
  assert.equal(enabled.status, 200);
  assert.match(enabled.headers.get('cache-control'), /no-store/);
  assert.deepEqual((await enabled.json()).studio_design, design);
  upstream = {...appearance, layout: 'standard'};
  const disabled = await (await get('/api/appearance')).json();
  assert.equal(disabled.layout, 'standard');
  assert.equal(disabled.studio_design, undefined);
}
check().then(() => process.exit(0), () => process.exit(1));
"""
