from src.mining.loader import DEFAULT_DICTIONARY, load_skill_dictionary
from src.skillgap import b200


def test_labels_are_well_formed():
    labels = b200.load()
    assert len(labels) == 200 and len({r["jd_id"] for r in labels}) == 200
    assert {r["annotator"] for r in labels} == {"nguyen_duy_hung"}
    assert all(r["annotation_origin"] == "human" and r["suggestions_shown"] is False for r in labels)
    data, *_ = load_skill_dictionary(DEFAULT_DICTIONARY)
    vocab = {s["canonical_name"] for s in data["skills"]}
    assert all(s in vocab for r in labels for s in r["skills"])
