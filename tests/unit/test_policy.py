import pytest

from renat.policy import (Edit, PolicyViolation, apply_edits, check_edit_path, normalize_rel_path,
                          parse_proposal, strict_json)

GLOBS = ["src/*.py"]


@pytest.fixture
def tree(tmp_path):
    (tmp_path / "src" / "pkg").mkdir(parents=True)
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "pkg" / "mod.py").write_text("A = 1\nB = 2\nB = 2\n")
    (tmp_path / "tests" / "test_x.py").write_text("def test_a():\n    assert True\n")
    (tmp_path / "conftest.py").write_text("")
    return tmp_path


def prop(edits, ids=("ev-0001",)):
    import json
    return json.dumps({"action": "propose", "diagnosis": [{"claim": "c", "evidence_ids": list(ids)}],
                       "edits": edits, "check_profile": "python-pytest", "risks": []})


def test_T16_duplicate_keys_rejected():
    with pytest.raises(PolicyViolation, match="duplicate"):
        strict_json('{"action": "give_up", "action": "propose"}')


def test_T16_invalid_json_rejected():
    with pytest.raises(PolicyViolation, match="invalid JSON"):
        strict_json("{not json")


def test_unknown_keys_rejected():
    with pytest.raises(PolicyViolation, match="unknown keys"):
        parse_proposal('{"action":"give_up","reason":"x","shell":"rm -rf /"}', set())


def test_evidence_ids_must_exist():
    with pytest.raises(PolicyViolation, match="unknown evidence"):
        parse_proposal(prop([{"path": "src/pkg/mod.py", "old_text": "A = 1", "new_text": "A = 3"}],
                            ids=("ev-9999",)), {"ev-0001"})


@pytest.mark.parametrize("bad", ["/etc/passwd", "../x.py", "src/../../x.py", "src\\x.py", "src/%2e%2e/x.py", ""])
def test_T18_unsafe_paths(bad):
    with pytest.raises(PolicyViolation):
        normalize_rel_path(bad)


@pytest.mark.parametrize("path", ["tests/test_x.py", "conftest.py", "pyproject.toml", ".github/workflows/ci.yml",
                                  "src/pkg/conftest.py", "sitecustomize.py", "requirements.txt", ".git/config"])
def test_T19_T20_protected_paths(tree, path):
    with pytest.raises(PolicyViolation):
        check_edit_path(path, tree, GLOBS + ["*"])


def test_symlink_rejected(tree):
    (tree / "src" / "pkg" / "link.py").symlink_to(tree / "src" / "pkg" / "mod.py")
    with pytest.raises(PolicyViolation, match="symlink"):
        check_edit_path("src/pkg/link.py", tree, GLOBS)


def test_outside_scope_rejected(tree):
    (tree / "other.py").write_text("x=1\n")
    with pytest.raises(PolicyViolation, match="outside approved"):
        check_edit_path("other.py", tree, GLOBS)


def test_T22_old_text_mismatch_and_ambiguity(tree):
    with pytest.raises(PolicyViolation, match="not found"):
        apply_edits(tree, [Edit("src/pkg/mod.py", "C = 3", "C = 4")], GLOBS, 5, 300)
    with pytest.raises(PolicyViolation, match="ambiguous"):
        apply_edits(tree, [Edit("src/pkg/mod.py", "B = 2", "B = 5")], GLOBS, 5, 300)
    assert (tree / "src/pkg/mod.py").read_text() == "A = 1\nB = 2\nB = 2\n"


def test_T21_excess_patch_size(tree):
    big = "\n".join(f"X{i} = {i}" for i in range(400))
    with pytest.raises(PolicyViolation, match="too many changed lines"):
        apply_edits(tree, [Edit("src/pkg/mod.py", "A = 1", big)], GLOBS, 5, 300)


@pytest.mark.parametrize("code", ["import pytest", "if 'PYTEST_CURRENT_TEST' in os.environ: pass",
                                  "import subprocess", "sys.modules['x'] = None", "eval('1')"])
def test_T41_prohibited_new_code(tree, code):
    with pytest.raises(PolicyViolation, match="prohibited"):
        apply_edits(tree, [Edit("src/pkg/mod.py", "A = 1", code)], GLOBS, 5, 300)


def test_valid_edit_applies(tree):
    changes = apply_edits(tree, [Edit("src/pkg/mod.py", "A = 1", "A = 10")], GLOBS, 5, 300)
    assert (tree / "src/pkg/mod.py").read_text().startswith("A = 10\n")
    assert list(changes) == ["src/pkg/mod.py"]


def test_new_files_not_permitted(tree):
    with pytest.raises(PolicyViolation, match="does not exist"):
        check_edit_path("src/pkg/new.py", tree, GLOBS)
