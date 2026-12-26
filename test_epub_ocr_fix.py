import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile, ZIP_STORED
from epub_ocr_fix import *

CONTAINER = b'<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>'
OPF = b'<package xmlns="http://www.idpf.org/2007/opf"><manifest><item id="c" href="chapter.xhtml" media-type="application/xhtml+xml"/><item id="n" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/></manifest><spine><itemref idref="c"/></spine></package>'
CHAPTER = b'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Test</title></head>
<body><p id="a">The rnouse sat on the fioor. <em>Thc</em> door was open.</p>
<p>The cat was sleeping.</p><pre>Thc code</pre><p>A <a href="#a">link</a> remains.</p></body></html>'''
def fixture(path, chapter=CHAPTER):
    with ZipFile(path,"w") as z:
        z.writestr("mimetype", b"application/epub+zip", compress_type=ZIP_STORED)
        z.writestr("META-INF/container.xml",CONTAINER)
        z.writestr("OPS/book.opf",OPF)
        z.writestr("OPS/chapter.xhtml",chapter)
        z.writestr("OPS/nav.xhtml",b'<html><body>Thc untouched TOC</body></html>')
        z.writestr("OPS/style.css",b'p { color: black; }')
        z.writestr("OPS/picture.png",b"fixture image bytes")


def deterministic(batch):
    replacements = {"rnouse":"mouse","fioor":"floor","Thc":"The"}
    return {"edits":[{"id":f.id,"old":old,"new":new}
                    for f in batch for old,new in replacements.items()
                    if f.text.count(old)==1]}


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.source=Path(self.tmp.name)/"source.epub"
        self.output=Path(self.tmp.name)/"out.epub"
        fixture(self.source)

    def tearDown(self):
        self.tmp.cleanup()

    def test_roundtrip(self):
        original=self.source.read_bytes()
        r=correct_epub(self.source,self.output,deterministic)
        self.assertEqual(len(r["accepted"]),3)
        self.assertEqual(r["documents_changed"],1)
        self.assertEqual(self.source.read_bytes(),original)
        with ZipFile(self.source) as old, ZipFile(self.output) as z:
            self.assertEqual(z.infolist()[0].filename,"mimetype")
            self.assertEqual(z.infolist()[0].compress_type,ZIP_STORED)
            self.assertIsNone(z.testzip())
            for name in old.namelist():
                if name!="OPS/chapter.xhtml":
                    self.assertEqual(old.read(name),z.read(name))
            tree=xml(z.read("OPS/chapter.xhtml"))
            self.assertIn("The mouse sat on the floor. The door was open.","".join(tree.itertext()))
            self.assertEqual(tree.xpath("//*[local-name()='em']/text()"),["The"])
            self.assertEqual(tree.xpath("//*[local-name()='a']/@href"),["#a"])
            self.assertEqual(tree.xpath("//*[local-name()='pre']/text()"),["Thc code"])
            self.assertIn(b"<!DOCTYPE html>",z.read("OPS/chapter.xhtml"))

    def test_empty_edits_keep_bytes(self):
        correct_epub(self.source,self.output,lambda _:{"edits":[]})
        with ZipFile(self.source) as a,ZipFile(self.output) as b:
            self.assertEqual({i:a.read(i) for i in a.namelist()},{i:b.read(i) for i in b.namelist()})

    def test_guardrails(self):
        item=fragments(xml(b"<html><body><p>Thc Thc mouse.</p></body></html>"),400)[0]
        edits=[{"id":item.id,"old":"Thc","new":"The"},
               {"id":999,"old":"mouse","new":"house"},
               {"id":item.id,"old":"mouse","new":"completely rewritten"},
               {"id":item.id,"old":"mouse","new":"\x00ouse"},
               {"id":item.id,"old":"mouse","new":" mouse"}]
        accepted,rejected=validate_apply([item],{"edits":edits})
        self.assertEqual(accepted,[])
        self.assertEqual(len(rejected),5)

    def test_case_only_style_change_rejected(self):
        f=fragments(xml(b"<html><body>TOM I</body></html>"),400)[0]
        a,r=validate_apply([f],{"edits":[{"id":0,"old":"TOM I","new":"Tom I"}]})
        self.assertFalse(a)
        self.assertEqual(len(r),1)

    def test_overlapping_edits_rejected(self):
        f=fragments(xml(b"<html><body>Thc rnouse</body></html>"),400)[0]
        a,r=validate_apply([f],{"edits":[{"id":0,"old":"Thc","new":"The"},{"id":0,"old":"hc","new":"he"}]})
        self.assertFalse(a)
        self.assertEqual(len(r),2)

    def test_batch_split_is_lossless(self):
        s="word "*1000
        parts=split_text(s,200)
        self.assertEqual("".join(parts),s)
        self.assertLessEqual(max(map(len,parts)),200)
        items=fragments(xml(("<html><body>"+s+"</body></html>").encode()),200)
        self.assertTrue(all(sum(len(f.text) for f in b)<=200 for b in batches(items,200)))

    def test_api_failure_leaves_no_output(self):
        def fail(_): raise RuntimeError("API error")
        with self.assertRaises(RuntimeError):
            correct_epub(self.source,self.output,fail)
        self.assertFalse(self.output.exists())

    def test_output_protection(self):
        self.output.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            correct_epub(self.source,self.output,deterministic)
        with self.assertRaises(ValueError):
            correct_epub(self.source,self.source,deterministic,overwrite=True)
        self.assertEqual(self.output.read_bytes(),b"existing")

    def test_preview_keeps_unprocessed_text(self):
        fixture(self.source, b'<html><body><p>Thc first.</p><p>'+b'clean '*70+b'</p><p>Thc last.</p></body></html>')
        r=correct_epub(self.source,self.output,deterministic,batch_chars=200,max_batches=1)
        self.assertTrue(r["limited"])
        with ZipFile(self.output) as z:
            t=z.read("OPS/chapter.xhtml")
            self.assertIn(b"The first.",t)
            self.assertIn(b"Thc last.",t)

    def test_document_filter(self):
        r=correct_epub(self.source,self.output,deterministic,documents=["OPS/chapter.xhtml"])
        self.assertEqual(len(r["accepted"]),3)
        with self.assertRaises(ValueError):
            correct_epub(self.source,self.output.with_name("bad.epub"),deterministic,documents=["missing.xhtml"])

    def rule_profile(self):
        p=self.source.with_suffix(".json")
        p.write_text(json.dumps({"name":"test", "character_replacements":{"š":"ą","\x9c":"ś"},
            "word_replacements":{"współ- czesnej":"współczesnej","przy-szłość":"przyszłość"}}))
        return p

    def test_deterministic_repeated_characters_and_words(self):
        original='<html><body><p>poczštek poczštek współ- czesnej przy-szło\x9cć</p>'
        original += '<p>nierówno-współ- czesnej polityczno-społeczny</p><pre>poczštek</pre></body></html>'
        fixture(self.source,original.encode())
        r=correct_epub(self.source,self.output,DeterministicCorrector(self.rule_profile()))
        self.assertEqual(r["replacements"],5)
        self.assertEqual(r["input_tokens"],0)
        with ZipFile(self.output) as z:
            t=z.read("OPS/chapter.xhtml").decode()
            self.assertIn("początek początek współczesnej przyszłość",t)
            self.assertIn("nierówno-współ- czesnej polityczno-społeczny",t)
            self.assertIn("<pre>poczštek</pre>",t)
        second=self.output.with_name("second.epub")
        r2=correct_epub(self.output,second,DeterministicCorrector(self.rule_profile()))
        self.assertEqual(r2["replacements"],0)
        with ZipFile(self.output) as a,ZipFile(second) as b:
            self.assertEqual({i:a.read(i) for i in a.namelist()},{i:b.read(i) for i in b.namelist()})

    def test_deterministic_invalid_profile(self):
        p=self.rule_profile()
        for bad in [{"character_replacements":{"a":"b","b":"c"}},{"word_replacements":{"cat":"dog"}},
                    {"character_replacements":{"a":" "}}]:
            p.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                DeterministicCorrector(p)

    def test_deterministic_cli_without_api_key(self):
        import subprocess,sys
        profile=self.rule_profile()
        fixture(self.source, '<html><body>poczštek</body></html>'.encode())
        env=dict(os.environ)
        env.pop("OPENAI_API_KEY",None)
        r=subprocess.run([sys.executable,"epub_ocr_fix.py",str(self.source),str(self.output),
                          "--mode","deterministic","--rules",str(profile)],
                         env=env,capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn("Tokens: 0 in / 0 out",r.stdout)
        with ZipFile(self.output) as z:
            self.assertIn("początek",z.read("OPS/chapter.xhtml").decode())

    def test_utf8_polish(self):
        def fix(batch):
            return {"edits":[{"id":batch[0].id,"old":"ksiażkę","new":"książkę"}]}
        fixture(self.source, '<html><body><p>Czytam ksiażkę.</p></body></html>'.encode())
        correct_epub(self.source,self.output,fix)
        with ZipFile(self.output) as z:
            self.assertIn("Czytam książkę.",z.read("OPS/chapter.xhtml").decode())

if __name__=="__main__":
    unittest.main()
