from src.preparation.skill_dictionary import extract, load


def names(text):
    return {item['canonical_name'] for item in extract(text)}


def test_reviewed_skills_and_rest_identity():
    dictionary, _ = load()
    approved = {s['canonical_name']: s for s in dictionary['skills'] if s['review_status'] == 'approved'}
    assert {'Java', 'C', 'Go', 'R', 'REST API'} <= approved.keys()
    assert approved['REST API']['skill_id'] == 'skill_rest_api'
    assert sum(s['canonical_name'] == 'REST API' for s in dictionary['skills']) == 1


def test_short_aliases_require_programming_context():
    assert {'Java', 'JavaScript'} <= names('Java and JavaScript')
    assert 'C' in names('C programming')
    assert 'C' not in names('C++ and C#')
    assert 'Go' in names('Java, Go, Python')
    assert 'Go' not in names('go to work')
    assert 'Go' not in names('Programming team: we go beyond expectations')
    assert 'R' in names('Python/R')
    assert 'R' not in names('R&D')
    assert 'REST API' in names('RESTful APIs and REST APIs')


def test_evidence_offsets():
    text = 'Experience with Java and REST APIs'
    for hit in extract(text):
        assert text[hit['start']:hit['end']] == hit['quote']
