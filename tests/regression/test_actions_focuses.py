"""National focuses in hoi4_get_available_actions: the tree, readiness, length and what a row is cut to."""
import pytest

from _builders_actions import call, focus_rows, focuses, make_service

TREE = 'focus_tree=spanish_focus'


# finding actions-07
def test_closed_branch_is_left_out_and_one_dlc_variant_is_ready(tmp_path):
    tree = '''focus_tree = { id = spanish_focus
 focus = { id = SPA_plain cost = 10 }
 focus = { id = SPA_hidden_branch cost = 10 allow_branch = { always = no } }
 focus = { id = SPA_dlc_branch cost = 10 allow_branch = { has_dlc = "Not Enabled DLC" } }
 focus = { id = SPA_nodlc_branch cost = 10 allow_branch = { NOT = { has_dlc = "Not Enabled DLC" } } }
}
'''
    # DLC rules follow the campaign's own list of enabled DLC.
    block = focuses(make_service(tmp_path / 'dlcs', focus=tree, country=TREE, root='dlcs={ "Some DLC" }'), limit=30)
    assert sorted(row['key'] for row in block['available'] if row['ready'] == 'yes') == ['SPA_nodlc_branch', 'SPA_plain']
    assert block['available_total'] == 2
    # Without that list the two DLC variants are unknown, never both ready.
    rows = focus_rows(make_service(tmp_path / 'no_dlcs', focus=tree, country=TREE), limit=30)
    assert 'SPA_hidden_branch' not in rows
    assert (rows['SPA_dlc_branch']['ready'], rows['SPA_nodlc_branch']['ready']) == ('unknown', 'unknown')


JOINT = '''focus_tree = { id = spanish_focus shared_focus = SHARED_root shared_focus = JOINT_root
 focus = { id = SPA_a cost = 10 }
}
shared_focus = { id = SHARED_root cost = 5 }
shared_focus = { id = SHARED_child cost = 5 prerequisite = { focus = SHARED_root } }
joint_focus = { id = JOINT_root cost = 5 }
joint_focus = { id = JOINT_child cost = 5 prerequisite = { focus = JOINT_root } }
joint_focus = { id = OTHER_joint cost = 5 }
'''


# finding actions-09
def test_joint_focus_the_tree_pulls_in_is_offered(tmp_path):
    block = focuses(make_service(tmp_path, focus=JOINT, country=TREE), limit=30)
    assert sorted(row['key'] for row in block['available']) == ['JOINT_root', 'SHARED_root', 'SPA_a']
    assert block['available_total'] == 3


# finding actions-12
def test_leads_to_leaves_out_what_a_completed_focus_has_locked_out(tmp_path):
    # SPA_left was taken, so SPA_right is excluded. Behind SPA_common: SPA_ok is open, SPA_direct is
    # excluded by SPA_left, SPA_indirect also needs SPA_right, and SPA_both also needs the open SPA_other.
    tree = '''focus_tree = { id = spanish_focus
 focus = { id = SPA_root cost = 10 }
 focus = { id = SPA_left cost = 10 prerequisite = { focus = SPA_root } mutually_exclusive = { focus = SPA_right } }
 focus = { id = SPA_right cost = 10 prerequisite = { focus = SPA_root } mutually_exclusive = { focus = SPA_left } }
 focus = { id = SPA_common cost = 10 prerequisite = { focus = SPA_root } }
 focus = { id = SPA_other cost = 10 prerequisite = { focus = SPA_root } }
 focus = { id = SPA_ok cost = 10 prerequisite = { focus = SPA_common } }
 focus = { id = SPA_direct cost = 10 prerequisite = { focus = SPA_common } mutually_exclusive = { focus = SPA_left } }
 focus = { id = SPA_indirect cost = 10 prerequisite = { focus = SPA_common } prerequisite = { focus = SPA_right } }
 focus = { id = SPA_both cost = 10 prerequisite = { focus = SPA_common } prerequisite = { focus = SPA_other } }
}
'''
    rows = focus_rows(make_service(tmp_path, focus=tree, country=TREE, focus_save='completed="SPA_root" completed="SPA_left"'), limit=30)
    assert 'SPA_right' not in rows and 'SPA_direct' not in rows
    assert rows['SPA_common']['leads_to'] == ['SPA_ok', 'SPA_both (also needs SPA_other)']


# finding actions-14
def test_capitulated_country_can_start_only_focuses_that_allow_it(tmp_path):
    tree = '''focus_tree = { id = spanish_focus
 focus = { id = SPA_home cost = 10 }
 focus = { id = SPA_exile cost = 10 available_if_capitulated = yes }
}
'''
    rows = focus_rows(make_service(tmp_path / 'exile', focus=tree, country=TREE, diplo='capitulated=yes'))
    assert rows['SPA_exile']['ready'] == 'yes'
    assert rows['SPA_home']['ready'] == 'no' and rows['SPA_home']['failed'][0].startswith('country has capitulated')
    free = focus_rows(make_service(tmp_path / 'free', focus=tree, country=TREE))
    assert (free['SPA_home']['ready'], free['SPA_exile']['ready']) == ('yes', 'yes')


# finding actions-15, claims1-19, invariants-15, regress2-15
def test_focus_days_follow_the_installed_define_and_the_row_in_progress_tells_days_left(tmp_path):
    tree = 'focus_tree = { id = spanish_focus focus = { id = SPA_now cost = 10 } focus = { id = SPA_b cost = 8 } }\n'
    defines = {'common/defines/00_defines.lua': 'NDefines = {\nNFocus = {\n\tFOCUS_POINT_DAYS = 5, -- days per point\n},\n}\n'}
    progress = 'current="SPA_now" progress=12'
    svc = make_service(tmp_path / 'five', focus=tree, country=TREE, focus_save=progress, extra=defines)
    rows = focus_rows(svc)
    assert rows['SPA_b']['days'] == 40 and 'days_left' not in rows['SPA_b']
    assert (rows['SPA_now']['in_progress'], rows['SPA_now']['days'], rows['SPA_now']['days_left']) == (True, 50, 38)
    # The same lengths as the two other tools that report them.
    section = call(svc, 'hoi4_get_country_details', fields=['focus'])['sections']['focus']
    assert (section['days_total'], section['days_left']) == (50, 38)
    assert call(svc, 'hoi4_lookup_game_data', query='SPA_b', kind='focus')['items'][0]['days'] == 40
    # Without the define a focus point is 7 days.
    default = focus_rows(make_service(tmp_path / 'seven', focus=tree, country=TREE, focus_save=progress))
    assert (default['SPA_now']['days'], default['SPA_now']['days_left'], default['SPA_b']['days']) == (70, 58, 56)


# finding actions-16
def test_joint_focus_in_progress_names_the_tree_that_pulls_it_in(tmp_path):
    tree = '''focus_tree = { id = spanish_focus shared_focus = JOINT_root
 focus = { id = SPA_done cost = 10 }
 focus = { id = SPA_a cost = 10 }
}
joint_focus = { id = JOINT_root cost = 5 }
joint_focus = { id = JOINT_child cost = 5 prerequisite = { focus = JOINT_root } }
joint_focus = { id = OTHER_joint cost = 5 }
'''
    block = focuses(make_service(tmp_path, focus=tree, focus_save='current="JOINT_root" progress=2 completed="SPA_done"'))
    assert block['tree'] == 'spanish_focus' and block['tree_inferred_from'] == 'current focus'
    assert sorted(row['key'] for row in block['available']) == ['JOINT_root', 'SPA_a']


# finding regress2-14
def test_joint_focus_no_tree_pulls_in_identifies_no_tree(tmp_path):
    tree = ('focus_tree = { id = nordic_focus focus = { id = NOR_a cost = 1 } }\n'
            'joint_focus = { id = JOINT_defence cost = 10 }\njoint_focus = { id = JOINT_other cost = 10 }\n')
    block = focuses(make_service(tmp_path / 'joint', focus=tree, focus_save='current="JOINT_defence" progress=2'))
    # Unknown, not zero: no tree is named and nothing is offered.
    assert block['tree_known'] is False and 'tree' not in block and 'available_total' not in block and 'available' not in block
    own = focuses(make_service(tmp_path / 'own', focus=tree, focus_save='current="NOR_a" progress=0'))
    assert own['tree'] == 'nordic_focus' and own['tree_inferred_from'] == 'current focus'


NO_TREE_KEY = {
    'shared_focus_of_one_tree_in_progress': ('current="SHARED_root" progress=12', 'spanish_focus', 'current focus'),
    'no_focus_selected_completed_focus_of_one_tree': ('progress=3 completed="SPA_a"', 'spanish_focus', 'completed focuses'),
    'completed_focuses_of_two_trees': ('progress=3 completed="SPA_a" completed="OTH_a"', None, None),
    'nothing_to_go_by': ('progress=0', None, None),
}


# finding actions-17
@pytest.mark.parametrize('case', sorted(NO_TREE_KEY))
def test_tree_is_inferred_only_when_the_saved_focuses_point_to_exactly_one(tmp_path, case):
    tree = '''focus_tree = { id = spanish_focus shared_focus = SHARED_root
 focus = { id = SPA_a cost = 10 }
 focus = { id = SPA_b cost = 10 prerequisite = { focus = SPA_a } }
}
focus_tree = { id = other_focus focus = { id = OTH_a cost = 10 } }
shared_focus = { id = SHARED_root cost = 5 }
'''
    focus_save, expected, source = NO_TREE_KEY[case]
    block = focuses(make_service(tmp_path, focus=tree, focus_save=focus_save))
    assert block.get('tree') == expected and block.get('tree_inferred_from') == source
    assert (block.get('tree_known') is False) == (expected is None)


# finding actions-22
def test_cut_excludes_and_description_say_they_were_cut(tmp_path):
    words = ' '.join('word%03d' % i for i in range(60))
    loc = ''.join(f' F_x{i}:0 "Excl {i}"\n' for i in range(5)) + f' SPA_long_desc:0 "{words}"\n SPA_pick_desc:0 "Short."\n'
    tree = ('focus_tree = { id = spanish_focus\n'
            ' focus = { id = SPA_pick cost = 10 mutually_exclusive = { focus = F_x0 focus = F_x1 focus = F_x2 focus = F_x3 focus = F_x4 } }\n'
            + ''.join(f' focus = {{ id = F_x{i} cost = 10 }}\n' for i in range(5)) + ' focus = { id = SPA_long cost = 10 }\n}\n')
    rows = focus_rows(make_service(tmp_path, focus=tree, loc=loc, country=TREE), limit=30)
    assert rows['SPA_pick']['excludes'] == ['Excl 0', 'Excl 1', 'Excl 2'] and rows['SPA_pick']['excludes_total'] == 5
    assert rows['SPA_pick']['description'] == 'Short.' and 'description_truncated' not in rows['SPA_pick']
    long = rows['SPA_long']
    # Cut at a word, and flagged.
    assert long['description_truncated'] is True and len(long['description']) <= 200
    assert words.startswith(long['description']) and long['description'].split()[-1] in words.split()
