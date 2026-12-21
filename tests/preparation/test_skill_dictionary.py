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


def _names(text):
    return {r['canonical_name'] for r in extract(text)}


def test_v03_ordinary_words_are_not_tools():
    for text in ('We make sure you grow', 'the ability to excel in this role', 'Build ReAct-style agents',
                 'react to changes quickly', 'relax and spark creativity', 'vẽ sketch tay ý tưởng',
                 'Company trip every spring', 'Send us your GitHub/portfolio', 'Triển khai Oracle ERP Cloud',
                 'https://careerviet.vn/viec-lam/qa.35C86156.html'):
        assert _names(text) == set(), text


def test_v03_common_names_are_found():
    cases = {
        'Thành thạo ReactJS, NodeJS, VueJS, NextJS': {'React', 'Node.js', 'Vue.js', 'Next.js'},
        'React with Redux': {'React', 'Redux'},
        'Biết CMake, Make, GDB': {'CMake', 'Make'},
        'Word, Excel, Power BI, Tableau': {'Excel', 'Power BI', 'Tableau'},
        'Hadoop, Spark, Kafka': {'Hadoop', 'Apache Spark', 'Apache Kafka'},
        'CSDL: Oracle, MySQL': {'Oracle Database', 'MySQL'},
        'Java, Spring, Hibernate': {'Java', 'Spring Framework', 'Hibernate'},
        'Photoshop, Illustrator, Sketch, Figma': {'Photoshop', 'Illustrator', 'Sketch', 'Figma'},
        'CI/CD với GitHub Actions': {'CI/CD', 'GitHub Actions'},
        'Có chứng chỉ CCNA, MCSA': {'Cisco Networking', 'Windows Server'},
    }
    for text, expected in cases.items():
        assert _names(text) == expected, text


def test_v03_three_extractors_agree():
    from src.decision import data_loader as decision
    from src.mining import loader as mining
    text = 'Java, Spring Boot, ReactJS; make sure to use Spark, Kafka và MS SQL Server trên AWS CloudWatch'
    m = set(mining.extract_skills(text, mining.load_skill_dictionary()[1]))
    d = set(decision.extract_skills_from_text(text, decision.load_skill_dictionary()[1]))
    assert m == d == _names(text)
