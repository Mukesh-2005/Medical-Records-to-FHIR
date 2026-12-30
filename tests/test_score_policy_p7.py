"""The P7 line of tools/ood/score_policy.py counts a written birth date only while a birth-date conflict is open in the same packet (invented resources and a temporary folder)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'src'), os.path.join(ROOT, 'tools', 'ood')]
import score_policy as S


def patient(**more):
    return dict(resourceType='Patient', id='p', **more)


def test_a_birth_date_with_no_birth_date_conflict_is_not_counted():
    assert not S.birth_date_written_in_conflict(patient(birthDate='1980-03-04'), set())
    assert not S.birth_date_written_in_conflict(patient(birthDate='1980-03-04'), {'sex', 'medicine strength', 'measurement'})


def test_a_birth_date_while_a_birth_date_conflict_is_open_is_counted():
    assert S.birth_date_written_in_conflict(patient(birthDate='1980-03-04'), {'birth date'})
    assert S.birth_date_written_in_conflict(patient(birthDate='1980-03-04'), {'sex', 'birth date'})


def test_no_birth_date_written_is_never_counted_and_other_resources_are_ignored():
    assert not S.birth_date_written_in_conflict(patient(), {'birth date'})
    assert not S.birth_date_written_in_conflict(dict(resourceType='Observation', birthDate='1980-03-04'), {'birth date'})


def test_conflict_types_are_read_from_conflicts_csv(tmp_path):
    assert S.open_conflict_types(str(tmp_path)) == set()
    (tmp_path / 'conflicts.csv').write_text('conflict,type,about,values,pages,fact_ids\nC001,birth date,patient,x,"1, 4",a\nC002,sex,patient,y,"2, 5",b\nC003,birth date,patient,z,"3, 6",c\n', encoding='utf-8')
    assert S.open_conflict_types(str(tmp_path)) == {'birth date', 'sex'}
