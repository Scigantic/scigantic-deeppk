import pytest

import scigantic_deeppk as deeppk

_ASPIRIN = "CC(=O)OC1=CC=CC=C1C(=O)O"

# Deep-PK has no SLA and CI runs several matrix jobs against it concurrently,
# so the timeout here is generous on purpose -- a real job usually finishes
# in under 90s, but this leaves room for a slow day on their server.


def test_invalid_pred_type_raises():
    with pytest.raises(ValueError):
        deeppk.predict(_ASPIRIN, pred_type="not_a_real_pred_type")


@pytest.mark.live
def test_single_molecule_metabolism_prediction():
    df = deeppk.predict(_ASPIRIN, pred_type="metabolism", poll_interval=8, timeout=280)
    assert len(df) == 1
    assert df["SMILES"].iloc[0] == _ASPIRIN
    assert "[Metabolism/CYP 3A4 Inhibitor] Predictions" in df.columns


@pytest.mark.live
def test_batch_prediction_returns_one_row_per_molecule():
    smiles = [_ASPIRIN, "CC(C)Cc1ccc(cc1)C(C)C(=O)O"]  # aspirin, ibuprofen
    df = deeppk.predict(smiles, pred_type="metabolism", poll_interval=8, timeout=280)
    assert len(df) == 2
    assert list(df["SMILES"]) == smiles


@pytest.mark.live
def test_timeout_raises_before_job_ever_finishes():
    with pytest.raises(TimeoutError):
        deeppk.predict(_ASPIRIN, pred_type="admet", poll_interval=1, timeout=0.01)


# Offline coverage of the same code paths, with the HTTP layer replaced.


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


def _patch_api(monkeypatch, results, posted=None):
    """POST returns a job id; GET returns each item of `results` in turn."""
    queue = list(results)

    def post(url, **kwargs):
        if posted is not None:
            posted.append(kwargs)
        return _Resp({"job_id": "job-1"})

    def get(url, **kwargs):
        return _Resp(queue.pop(0))

    monkeypatch.setattr(deeppk.requests, "post", post)
    monkeypatch.setattr(deeppk.requests, "get", get)
    monkeypatch.setattr(deeppk.time, "sleep", lambda s: None)


def test_single_prediction_offline(monkeypatch):
    posted = []
    _patch_api(
        monkeypatch,
        [{"status": "running"}, {"0": {"SMILES": _ASPIRIN, "score": 0.5}}],
        posted,
    )
    df = deeppk.predict(_ASPIRIN, pred_type="metabolism")
    assert list(df["SMILES"]) == [_ASPIRIN]
    assert posted[0]["data"] == {"smiles": _ASPIRIN, "pred_type": "metabolism"}


def test_batch_prediction_offline_returns_one_row_per_molecule(monkeypatch):
    smiles = [_ASPIRIN, "CC(C)Cc1ccc(cc1)C(C)C(=O)O"]
    posted = []
    _patch_api(
        monkeypatch,
        [{"0": {"SMILES": smiles[0]}, "1": {"SMILES": smiles[1]}}],
        posted,
    )
    df = deeppk.predict(smiles, pred_type="metabolism")
    assert len(df) == 2
    assert list(df["SMILES"]) == smiles
    assert posted[0]["files"]["smiles_file"][1] == "smiles\n" + "\n".join(smiles) + "\n"


def test_json_string_result_is_decoded(monkeypatch):
    _patch_api(monkeypatch, ['{"0": {"SMILES": "C"}}'])
    assert len(deeppk.predict("C")) == 1


def test_timeout_offline(monkeypatch):
    _patch_api(monkeypatch, [{"status": "running"}] * 5)
    with pytest.raises(TimeoutError):
        deeppk.predict(_ASPIRIN, timeout=-1)


def test_rejected_submission_raises(monkeypatch):
    monkeypatch.setattr(deeppk.requests, "post", lambda url, **kw: _Resp({"message": "bad"}))
    with pytest.raises(deeppk.DeepPKError):
        deeppk.predict("not smiles")


def test_failed_job_raises(monkeypatch):
    _patch_api(monkeypatch, [{"message": "job failed"}])
    with pytest.raises(deeppk.DeepPKError):
        deeppk.predict(_ASPIRIN)


def test_cyp_reference_filters_offline(monkeypatch):
    import pandas as pd

    frame = pd.DataFrame(
        {
            "isoform": ["cyp3a4", "cyp3a4", "cyp2d6"],
            "kind": ["inhibitor", "substrate", "inhibitor"],
            "split": ["training"] * 3,
            "smiles": ["C", "CC", "CCC"],
            "label": [0, 1, 1],
        }
    )
    monkeypatch.setattr(deeppk.pd, "read_parquet", lambda url: frame)
    out = deeppk.cyp_reference("cyp3a4", "substrate")
    assert list(out["smiles"]) == ["CC"]
