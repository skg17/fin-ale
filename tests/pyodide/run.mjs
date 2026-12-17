// Runs the calculation tests inside Pyodide, the Python that visitors' browsers run.
// Usage: node run.mjs <json: { name: folder } of the pure Python packages that pytest needs>
import { cpSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../", import.meta.url));
const pyodideFolder = join(root, "dist", "site", "pyodide");
const { loadPyodide } = await import(join(pyodideFolder, "pyodide.mjs"));
const pyodide = await loadPyodide({ indexURL: pyodideFolder });
await pyodide.loadPackage(["pydantic", "tzdata"], { messageCallback() {} });

// Copies, so nothing Python does can touch the real files.
const work = mkdtempSync(join(tmpdir(), "fin-ale-pyodide-"));
let failed = 1;
try {
  const skip = (path) => !path.includes("__pycache__");
  for (const name of ["tests", "tools", "docs", "web"]) cpSync(join(root, name), join(work, "project", name), { recursive: true, filter: skip });
  cpSync(join(root, "dist", "site", "fin_ale.zip"), join(work, "fin_ale.zip"));
  for (const [name, path] of Object.entries(JSON.parse(process.argv[2]))) cpSync(path, join(work, "packages", name), { recursive: true, filter: skip });
  pyodide.FS.mkdirTree("/work");
  pyodide.FS.mount(pyodide.FS.filesystems.NODEFS, { root: work }, "/work");
  failed = pyodide.runPython(`
import sys
# The code under test is the file the site ships, not the source folder.
sys.path[:0] = ["/work/fin_ale.zip", "/work/packages", "/work/project/tests"]
import pydantic, pytest, fin_ale
assert "fin_ale.zip" in fin_ale.__file__
print("Python", sys.version.split()[0], sys.platform, "pydantic", pydantic.VERSION)
tests = [f"/work/project/tests/test_{name}.py" for name in ("plays", "recap", "consistency")]
int(pytest.main([*tests, "-q", "--noconftest", "-c", "/dev/null", "--rootdir=/work/project",
                 "-p", "no:cacheprovider", "-p", "no:faulthandler"]))
`);
} catch (err) {
  console.error(String(err.stack ?? err).slice(0, 4000)); // Node would print all of Pyodide with it
} finally {
  rmSync(work, { recursive: true, force: true });
}
process.exit(failed);
