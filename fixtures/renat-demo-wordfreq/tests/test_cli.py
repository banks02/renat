from wordfreq.__main__ import main


def test_missing_file_exits_2(tmp_path, capsys):
    assert main(["top", str(tmp_path / "nope.txt")]) == 2
    assert "error: cannot read" in capsys.readouterr().err


def test_top_cli(tmp_path, capsys):
    f = tmp_path / "t.txt"
    f.write_text("a a b")
    assert main(["top", str(f), "--n", "2"]) == 0
    assert capsys.readouterr().out == "a 2\nb 1\n"
