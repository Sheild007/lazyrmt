import pytest

from lazyrmt import __version__
from lazyrmt.__main__ import main


def test_version(capsys):
    with pytest.raises(SystemExit) as exit_:
        main(["--version"])
    assert exit_.value.code == 0
    assert capsys.readouterr().out == f"lazyrmt {__version__}\n"


def test_pair_prints_a_code_and_stores_it_under_the_new_name(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr("shutil.which", lambda _: None)  # no QR code
    main(["pair"])
    assert "Pairing code:" in capsys.readouterr().out
    assert (tmp_path / "lazyrmt" / "pairing.json").is_file()
