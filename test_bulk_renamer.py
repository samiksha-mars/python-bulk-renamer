import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from bulk_renamer import RenameError, Rules, apply, list_files, main, new_name, plan, split_name


class SplitNameTest(unittest.TestCase):

    def test_split(self):
        self.assertEqual(split_name("photo.jpg"), ("photo", ".jpg"))
        self.assertEqual(split_name("archive.tar.gz"), ("archive.tar", ".gz"))
        self.assertEqual(split_name("README"), ("README", ""))
        self.assertEqual(split_name(".bashrc"), (".bashrc", ""))
        self.assertEqual(split_name("photo.jpg", include_ext=True), ("photo.jpg", ""))


class NewNameTest(unittest.TestCase):

    def test_replace_keeps_extension(self):
        self.assertEqual(new_name("a.txt.txt", 0, Rules(find="txt", replace="md")), "a.md.txt")

    def test_include_ext(self):
        self.assertEqual(new_name("a.JPG", 0, Rules(case="lower", include_ext=True)), "a.jpg")

    def test_ignore_case_literal(self):
        rules = Rules(find="IMG", replace="photo", ignore_case=True)
        self.assertEqual(new_name("img_1.png", 0, rules), "photo_1.png")

    def test_literal_replacement_is_not_a_template(self):
        rules = Rules(find="a", replace=r"\1", ignore_case=True)
        self.assertEqual(new_name("a.txt", 0, rules), r"\1.txt")

    def test_regex_groups(self):
        rules = Rules(find=r"(\d+)-(\d+)", replace=r"\2-\1", regex=True)
        self.assertEqual(new_name("01-12.log", 0, rules), "12-01.log")

    def test_prefix_suffix_case(self):
        rules = Rules(prefix="new_", suffix="_v2", case="upper")
        self.assertEqual(new_name("draft.doc", 0, rules), "new_DRAFT_v2.doc")

    def test_numbering(self):
        rules = Rules(number_start=9, number_width=3, number_sep="-")
        self.assertEqual(new_name("a.txt", 0, rules), "009-a.txt")
        self.assertEqual(new_name("b.txt", 2, rules), "011-b.txt")


class TempDirTestCase(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def touch(self, *names):
        paths = []
        for name in names:
            path = self.root / name
            path.write_text(name, encoding="utf-8")
            paths.append(path)
        return paths

    def contents(self):
        return {p.name: p.read_text(encoding="utf-8") for p in self.root.iterdir() if p.is_file()}


class PlanTest(TempDirTestCase):

    def test_unchanged_files_are_skipped(self):
        files = self.touch("a.txt", "b.txt")
        self.assertEqual(plan(files, Rules(find="a", replace="c")), [(files[0], self.root / "c.txt")])

    def test_two_files_same_target(self):
        files = self.touch("a1.txt", "a2.txt")
        with self.assertRaisesRegex(RenameError, "both become"):
            plan(files, Rules(find=r"\d", replace="", regex=True))

    def test_would_overwrite_untouched_file(self):
        self.touch("b.txt")
        files = self.touch("a.txt")
        with self.assertRaisesRegex(RenameError, "overwrite"):
            plan(files, Rules(find="a", replace="b"))

    def test_would_overwrite_dangling_symlink(self):
        (self.root / "b.txt").symlink_to(self.root / "unmounted" / "b.txt")
        files = self.touch("a.txt")
        with self.assertRaisesRegex(RenameError, "overwrite"):
            plan(files, Rules(find="a", replace="b"))

    def test_empty_name_rejected(self):
        files = self.touch("abc")
        with self.assertRaisesRegex(RenameError, "invalid name"):
            plan(files, Rules(find="abc", replace=""))

    def test_slash_rejected(self):
        files = self.touch("a.txt")
        with self.assertRaisesRegex(RenameError, "invalid name"):
            plan(files, Rules(prefix="sub/"))


class ApplyTest(TempDirTestCase):

    def test_swap(self):
        a, b = self.touch("a.txt", "b.txt")
        apply([(a, b), (b, a)])
        self.assertEqual(self.contents(), {"a.txt": "b.txt", "b.txt": "a.txt"})

    def test_chain(self):
        files = self.touch("1.txt", "2.txt")
        apply(plan(files, Rules(number_start=2, include_ext=False, number_sep="", find=r"\d", regex=True)))
        self.assertEqual(self.contents(), {"2.txt": "1.txt", "3.txt": "2.txt"})

    def test_rollback_on_failure(self):
        a, b = self.touch("a.txt", "b.txt")
        bad_target = self.root / "missing-dir" / "x.txt"
        with self.assertRaises(OSError):
            apply([(a, b), (b, a), (self.touch("c.txt")[0], bad_target)])
        self.assertEqual(self.contents(), {"a.txt": "a.txt", "b.txt": "b.txt", "c.txt": "c.txt"})

    def test_rollback_when_moving_to_temp_fails(self):
        a, b = self.touch("a.txt", "b.txt")
        with self.assertRaises(OSError):
            apply([(a, b), (b, a), (self.root / "missing.txt", self.root / "x.txt")])
        self.assertEqual(self.contents(), {"a.txt": "a.txt", "b.txt": "b.txt"})


class ListFilesTest(TempDirTestCase):

    def test_filters(self):
        self.touch("b.jpg", "a.jpg", "c.png", ".hidden.jpg")
        (self.root / "dir.jpg").mkdir()
        self.assertEqual([p.name for p in list_files(self.root, "*.jpg")], ["a.jpg", "b.jpg"])
        self.assertEqual(len(list_files(self.root, "*.jpg", include_hidden=True)), 3)


class MainTest(TempDirTestCase):

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(self.root), *args])
        return code, out.getvalue(), err.getvalue()

    def test_preview_changes_nothing(self):
        self.touch("a.txt")
        code, out, _ = self.run_main("--prefix", "x")
        self.assertEqual(code, 0)
        self.assertIn("a.txt  ->  xa.txt", out)
        self.assertIn("--apply", out)
        self.assertEqual(list(self.contents()), ["a.txt"])

    def test_apply(self):
        self.touch("a.txt")
        code, out, _ = self.run_main("--prefix", "x", "--apply")
        self.assertEqual(code, 0)
        self.assertIn("Renamed 1 file(s).", out)
        self.assertEqual(list(self.contents()), ["xa.txt"])

    def test_nothing_to_rename(self):
        self.touch("a.txt")
        code, out, _ = self.run_main("-r", "zzz", "y")
        self.assertEqual((code, out.strip()), (0, "Nothing to rename."))

    def test_conflict_reported(self):
        self.touch("a1", "a2")
        code, _, err = self.run_main("-r", r"\d", "", "--regex", "--apply")
        self.assertEqual(code, 1)
        self.assertIn("both become", err)
        self.assertEqual(sorted(self.contents()), ["a1", "a2"])

    def test_failed_apply_reports_rollback(self):
        self.touch("a.txt")
        with mock.patch("bulk_renamer.apply", side_effect=PermissionError("denied")):
            code, _, err = self.run_main("--prefix", "x", "--apply")
        self.assertEqual(code, 1)
        self.assertIn("rolled back", err)

    def test_invalid_regex(self):
        with self.assertRaises(SystemExit) as ctx, redirect_stderr(io.StringIO()):
            main([str(self.root), "-r", "(", "x", "--regex"])
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
