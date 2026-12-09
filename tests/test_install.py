import json
from types import SimpleNamespace

import pytest

from nba_stats import __main__ as cli
from nba_stats import __version__, config


def test_install_check_rejects_editable_package_from_other_folder(tmp_path, monkeypatch, capsys):
    package = tmp_path / "package"
    package.mkdir()
    monkeypatch.setattr(config, "ROOT", package)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as error:
        cli.main(["check-install"])
    assert error.value.code == 2
    assert "otra carpeta" in capsys.readouterr().out


def test_diagnosis_identifies_version_and_root_without_showing_keys(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setenv("NBA_SOURCE", "nba_com")
    monkeypatch.setenv("NINJAS_API_KEY", "TEST_PRIVATE_NINJAS_123")
    cli.main(["diagnose"])
    output = capsys.readouterr().out
    report = json.loads(output)
    assert report["version"] == __version__
    assert report["NBA_SOURCE"] == "nba_com"
    assert report["carpeta_codigo"] == str(tmp_path)
    assert report["NINJAS_API_KEY_leida"] is True
    assert "TEST_PRIVATE" not in output


@pytest.mark.parametrize(
    "models,errors,message",
    [
        (17, ["Recurso rechazado."], "actualización quedó incompleta"),
        (1, [], "Modelo parcial"),
        (17, [], "Modelo guardado con 17/17"),
    ],
)
def test_saving_model_does_not_report_complete_success_after_partial_sync(
    tmp_path, monkeypatch, capsys, models, errors, message
):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setenv("NBA_DB", str(tmp_path / "case.sqlite"))
    monkeypatch.setenv("NBA_SOURCE", "nba_com")
    monkeypatch.setattr(cli, "update", lambda *a, **k: {"errors": errors})
    monkeypatch.setattr(
        cli,
        "load",
        lambda *a, **k: (SimpleNamespace(models={str(i): None for i in range(models)}), {}),
    )
    if errors or models < 17:
        with pytest.raises(SystemExit) as error:
            cli.main(["sync"])
        assert error.value.code == 2
    else:
        cli.main(["sync"])
    assert message in capsys.readouterr().out
