import json
from src.preparation.taxonomy import enrich


def test_generic_title_uses_job_duties_for_role():
    result = enrich({'title':'Software Engineer', 'duties':'Build backend APIs and backend services.',
                     'requirements':'Python and SQL are required.'})
    assert (result['role_family'],result['primary_role']) == ('Software Engineering','Backend')
    assert any(e['field']=='duties' for e in json.loads(result['role_evidence']))


def test_skills_do_not_force_role():
    result = enrich({'title':'Technical Specialist', 'duties':'Support customers.',
                     'requirements':'Python, Docker and AWS.'})
    assert result['primary_role']=='unknown'
    assert result['skill_count']==3


def test_same_family_tie_retains_unknown_role():
    result = enrich({'title':'Backend Frontend Engineer', 'duties':'', 'requirements':''})
    assert result['role_family']=='Software Engineering'
    assert result['primary_role']=='unknown'


def test_incidental_testing_does_not_relabel_developer_as_qa():
    result = enrich({'title':'Software Engineer',
                     'duties':'Build web services and perform testing before release.',
                     'requirements':'Python, SQL and code review.'})
    assert result['role_family']=='Software Engineering'
    assert result['primary_role']=='unknown'


def test_specific_title_wins_over_other_role_in_body():
    result = enrich({'title':'Data Engineer',
                     'duties':'Collaborate with a QA engineer and security engineer.',
                     'requirements':'Python and Spark.'})
    assert (result['role_family'],result['primary_role']) == ('Data & AI','Data Engineer')


def test_observed_cloud_title_variants():
    for title in ('Cloud Operations Engineer', 'Cloud Solution Architect',
                  'IT - Cloud Platform Engineering Lead'):
        result = enrich({'title':title, 'duties':'Operate cloud systems.', 'requirements':'AWS.'})
        assert result['primary_role'] == 'Cloud'


def test_technology_only_is_not_role():
    for title in ('Angular', 'Flutter', 'AWS', 'SAP'):
        assert enrich({'title': title})['primary_role'] == 'unknown'


def test_evidence_has_offsets_and_catalog_version():
    text = 'Senior Data Engineer'
    row = enrich({'title': text})
    hit = json.loads(row['role_evidence'])[0]
    assert text[hit['start']:hit['end']] == hit['quote']
    assert hit['taxonomy_version'] == '1.0.0'


def test_catalog_validates_duplicate_ids_bad_rules_and_parent(tmp_path):
    import copy, json, pytest
    from src.preparation.taxonomy import load_catalog
    source=load_catalog()[0]
    bad=copy.deepcopy(source);bad['rules'].append(copy.deepcopy(bad['rules'][0]))
    p=tmp_path/'bad.json';p.write_text(json.dumps(bad))
    with pytest.raises(ValueError,match='rule ID') : load_catalog(p)
    bad=copy.deepcopy(source);bad['rules'][0]['pattern']='('
    p.write_text(json.dumps(bad))
    with pytest.raises(Exception): load_catalog(p)
    bad=copy.deepcopy(source);bad['specializations']=[{'id':'x','role_id':'missing'}]
    p.write_text(json.dumps(bad))
    with pytest.raises(ValueError,match='parent'): load_catalog(p)


def test_config_added_role_is_supported_without_engine_change(tmp_path):
    import copy,json
    from src.preparation.taxonomy import load_catalog,enrich
    catalog=copy.deepcopy(load_catalog()[0]);catalog['roles'].append({'id':'custom_role','family_id':'software_engineering','name':'Custom Role','rule_ids':['custom:title','custom:duties']})
    catalog['rules'] += [
      {'id':'custom:title','target_type':'role','target_id':'custom_role','fields':['title'],'kind':'regex','pattern':'custom analyst','flags':['ignore_case'],'evidence_type':'anchor','status':'active'},
      {'id':'custom:duties','target_type':'role','target_id':'custom_role','fields':['duties'],'kind':'regex','pattern':'custom analyst','flags':['ignore_case'],'evidence_type':'anchor','status':'active'}]
    p=tmp_path/'custom.json';p.write_text(json.dumps(catalog))
    assert enrich({'title':'Custom Analyst'},p)['primary_role']=='Custom Role'
