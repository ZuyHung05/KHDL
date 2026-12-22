import json

from src.preparation.drift_check import build_baseline, check, main


def _rows(source, n, skills='Python; SQL; Docker', text='x' * 300, conf='high_heuristic'):
    return [{'source_id': source, 'skills': skills, 'duties': text, 'requirements': '',
             'role_confidence': conf} for _ in range(n)]


BASE = build_baseline(_rows('topcv', 200) + _rows('tinix', 200, skills='Java; Spring Boot'))


def test_batch_like_baseline_is_ok():
    assert check(_rows('topcv', 80), BASE)['status'] == 'ok'


def test_broken_parser_fails():
    report = check(_rows('topcv', 80, skills='', text=''), BASE)
    assert report['status'] == 'fail'
    assert {a['metric'] for a in report['alerts'] if a['level'] == 'fail'} >= {'empty_skill_rate', 'short_text_rate'}


def test_each_source_is_compared_with_its_own_baseline():
    # tinix has different skills from the corpus mix, but matches its own baseline
    assert check(_rows('tinix', 80, skills='Java; Spring Boot'), BASE)['status'] == 'ok'


def test_better_than_baseline_is_not_an_alert():
    base = build_baseline(_rows('topcv', 100) + _rows('topcv', 100, skills=''))
    assert check(_rows('topcv', 80), base)['alerts'] == [] or all(
        a['metric'] in ('mean_skills', 'skill_shift') for a in check(_rows('topcv', 80), base)['alerts'])


def test_role_drift_warns_but_does_not_block():
    report = check(_rows('topcv', 80, conf='insufficient_evidence'), BASE)
    assert report['status'] == 'warn'


def test_new_source_and_tiny_batch():
    new = check(_rows('newsite', 80), BASE)
    assert new['status'] == 'warn' and {a['group'] for a in new['alerts']} == {'nguồn chưa có mốc'}
    assert check(_rows('topcv', 5), BASE)['status'] == 'warn'
    assert check([], BASE)['status'] == 'fail'


def test_cli_strict_exit_code(tmp_path):
    import csv
    baseline = tmp_path / 'b.json'
    baseline.write_text(json.dumps(BASE), encoding='utf-8')
    batch = tmp_path / 'batch.csv'
    rows = _rows('topcv', 60, skills='', text='')
    with batch.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    report = tmp_path / 'r.json'
    assert main(['--input', str(batch), '--baseline', str(baseline), '--report', str(report), '--strict']) == 2
    assert json.loads(report.read_text(encoding='utf-8'))['status'] == 'fail'
    assert main(['--input', str(batch), '--baseline', str(baseline)]) == 0
