"""hoi4_get_sea_control(region=...): a term that matches no saved region is reported, and another
sea is never answered in its place."""
from _builders_intel2 import WAR_WITH_ENG, country, dominance, game, ok, save, service

NAMES = {10: 'Western Mediterranean', 11: 'Eastern Mediterranean', 12: 'Central Mediterranean', 13: 'North Sea', 14: 'Bay of Biscay'}


def sea_service(tmp_path, saved=(10, 11, 12, 13, 14)):
    """The game names all five regions; the save holds dominance for the ones in `saved`."""
    g = game(tmp_path, names={f'STRATEGICREGION_{rid}': name for rid, name in NAMES.items()})
    regions = ' '.join(f'{rid}={{ {dominance(("SPR", 120, 0.6), ("ENG", 60, 0.3))} }}' for rid in saved)
    text = save(country(body=f'diplomacy={{ active_relations={{ {WAR_WITH_ENG} }} }}') + country('ENG', party='democratic'),
                root=f'region={{ {regions} }}')
    return service(tmp_path, text, g)


def ask(svc, region):
    data = ok(svc, 'hoi4_get_sea_control', region=region)['data']
    return sorted(r['region'] for r in data.get('regions', [])), data


# finding claims1-08
def test_a_different_sea_is_never_answered_in_place_of_the_one_asked(tmp_path):
    svc = sea_service(tmp_path / 'all')
    # "Norwegian Sea" is close to "North Sea" by spelling, but it is another sea.
    answered, data = ask(svc, 'Norwegian Sea')
    assert answered == [] and data['not_found'] == ['Norwegian Sea'] and 'match' in data
    assert data['closest_saved_regions'] == {'Norwegian Sea': ['North Sea']}
    # A name with "Sea" added is widened to every region that carries the name, and that is said.
    answered, data = ask(svc, 'Mediterranean Sea')
    assert answered == ['Central Mediterranean', 'Eastern Mediterranean', 'Western Mediterranean']
    assert data['read_as'] == [dict(asked='Mediterranean Sea', read_as='mediterranean',
                                    regions=['Western Mediterranean', 'Eastern Mediterranean', 'Central Mediterranean'])]
    assert 'not_found' not in data
    # A region the save holds no dominance data for is not answered as its neighbour.
    answered, data = ask(sea_service(tmp_path / 'west', saved=(10,)), 'Eastern Mediterranean')
    assert answered == [] and data['not_found'] == ['Eastern Mediterranean']
    assert data['closest_saved_regions'] == {'Eastern Mediterranean': ['Western Mediterranean']}


# finding tolerance-05
def test_unmatched_names_and_ids_of_a_list_are_reported_as_not_found(tmp_path):
    svc = sea_service(tmp_path)
    answered, data = ask(svc, '10, 99')
    assert answered == ['Western Mediterranean'] and data['not_found'] == ['99']
    answered, data = ask(svc, 'Bay of Bengal')
    assert answered == [] and data['not_found'] == ['Bay of Bengal']
    assert data['closest_saved_regions']['Bay of Bengal'][0] == 'Bay of Biscay'
    # A number is an id and nothing else, and a part of a name still finds every region that contains it.
    assert ask(svc, '13')[0] == ['North Sea']
    assert ask(svc, 'mediterranean')[0] == ['Central Mediterranean', 'Eastern Mediterranean', 'Western Mediterranean']


# finding intel2-11
def test_a_comma_list_answers_what_matched_and_lists_the_rest(tmp_path):
    svc = sea_service(tmp_path)
    answered, data = ask(svc, 'North Sea, Atlantiss')
    assert answered == ['North Sea'] and data['not_found'] == ['Atlantiss'] and 'match' not in data
    answered, data = ask(svc, 'North Sea, Bay of Biscay, 10')
    assert answered == ['Bay of Biscay', 'North Sea', 'Western Mediterranean']
    assert not {'not_found', 'read_as', 'closest_saved_regions'} & set(data)
