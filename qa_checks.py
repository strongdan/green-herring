"""Additional local source-inventory and release-quality checks."""
from pathlib import Path, PurePosixPath
import ast
import hashlib
from html.parser import HTMLParser
from urllib.parse import urlsplit,unquote
import re
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent

def verify_inventory(root):
    """Verify the listed release files before executing any verification scripts."""
    root = Path(root).resolve()
    manifest = root / "SHA256SUMS"
    if not manifest.exists():
        return None  # Working checkpoint, not the packaged source tree.
    seen = set()
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not re.fullmatch(r"[0-9a-f]{64}  [^\r\n]+", line):
            raise ValueError("Malformed SHA256SUMS entry")
        digest, name = line.split("  ", 1)
        path = PurePosixPath(name)
        if (path.is_absolute() or ".." in path.parts or str(path) != name
                or "\\" in name or name in seen or name == "SHA256SUMS"):
            raise ValueError("Unsafe or duplicate manifest path")
        file = root / name
        if not file.is_file() or not file.resolve().is_relative_to(root) or file.is_symlink():
            raise ValueError("Missing or unsafe manifest file")
        if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
            raise ValueError("Source hash mismatch: "+name)
        seen.add(name)
    if not seen:
        raise ValueError("Empty manifest")
    return len(seen)

class Quality(unittest.TestCase):
    def test_inventory_accepts_only_matching_unique_paths(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            path=root/"a.txt"
            path.write_bytes(b"sample")
            digest=hashlib.sha256(path.read_bytes()).hexdigest()
            valid=digest+"  a.txt\n"
            manifest=root/"SHA256SUMS"
            manifest.write_text(valid)
            self.assertEqual(verify_inventory(root),1)
            for bad in (valid+valid,"0"*64+"  a.txt\n",
                        digest+"  ../a.txt\n",digest+"  /a.txt\n",
                        digest+"  ./a.txt\n",digest+"  missing.txt\n",
                        digest+"  a\\b.txt\n","", "bad\n"):
                manifest.write_text(bad)
                with self.assertRaises(ValueError):verify_inventory(root)
            manifest.write_text(valid)
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError):verify_inventory(root)
    def test_source_manifest(self):
        checked=verify_inventory(ROOT)
        if checked is not None:
            self.assertGreater(checked,100)
    def test_python_source_parses(self):
        for path in ROOT.rglob("*.py"):
            if "__pycache__" in path.parts:continue
            with self.subTest(file=path.relative_to(ROOT)):
                ast.parse(path.read_text(encoding="utf-8"),filename=str(path.name))
    def test_authored_docs_use_plain_punctuation(self):
        for name in ("README.md","START.md","DEMO-RESULTS.md"):
            with self.subTest(file=name):
                text=(ROOT/name).read_text()
                self.assertNotRegex(text,"[;—–]")
    def test_rendered_pages_have_unique_ids_and_resolvable_local_links(self):
        class Links(HTMLParser):
            def __init__(self):
                super().__init__()
                self.ids=[]
                self.links=[]
            def handle_starttag(self,tag,attrs):
                a=dict(attrs)
                if "id" in a:self.ids.append(a["id"])
                self.links.extend(a[k] for k in ("href","src") if k in a)
        # Template files contain replacement anchors and are not rendered pages.
        pages=[ROOT/"index.html",ROOT/"Unanimous.html"]
        pages.extend(ROOT/"base"/n for n in ("index.html","workflow.html","replay.html","comparison.html"))
        for page in pages:
            parsed=Links()
            parsed.feed(page.read_text())
            with self.subTest(page=page.relative_to(ROOT)):
                self.assertEqual(len(parsed.ids),len(set(parsed.ids)))
                for link in parsed.links:
                    url=urlsplit(link)
                    if url.scheme or url.netloc:
                        self.fail(f"Unexpected external page link: {link}")
                    if not url.path:
                        if url.fragment:self.assertIn(unquote(url.fragment),parsed.ids)
                        continue
                    target=(page.parent/unquote(url.path)).resolve()
                    self.assertTrue(target.is_relative_to(ROOT) and target.exists(),link)
    def test_source_has_no_live_auth_or_transport(self):
        # A packaged review is deliberately offline. Historical records are not executables.
        if (ROOT/"SHA256SUMS").exists():
            for name in ("local_auth.py","run_trial.py","ledger.json","first-trial-ledger.json","inputs.b64"):
                self.assertFalse((ROOT/name).exists(),name)
        self.assertIn('raise ClientError("Offline edition")',(ROOT/"base/subq_client.py").read_text())
        self.assertIn('default-src \'none\'',(ROOT/"view.html.in").read_text())

if __name__=="__main__":
    unittest.main(verbosity=2)
