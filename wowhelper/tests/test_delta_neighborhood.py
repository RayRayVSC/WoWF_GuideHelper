"""Exact-edge and coordinate checks before reusing a directed subgraph of a mutable graph."""
import numpy as np
from scipy.sparse import csr_matrix

import navsnap_floor as floor
from navsnap_delta import ChangedRows
from test_snapshot_stand_pieces import chain


def mutable_fixture(tmp_path):
    m = chain(tmp_path)
    m.gadj = m.gadj_all = ChangedRows(m.gadj_all)
    return m


def matrix(m):
    return floor.local_ground(m,0,{i:30.0 for i in range(65)},floor.destinations(m.gadj_all),np,csr_matrix)[1]


def test_exact_same_mutable_rows_can_reuse(tmp_path):
    m = mutable_fixture(tmp_path)
    graph = matrix(m)
    assert graph is matrix(m)
    m.gadj_all[30] = list(m.gadj_all[30])
    assert graph is matrix(m)


def test_equal_row_lengths_changed_endpoint_and_inplace_repair(tmp_path):
    m = mutable_fixture(tmp_path)
    m.gadj_all[31] = [(30,1.),(32,1.)]
    first = matrix(m)
    m.gadj_all[31][1] = (30,1.)
    second = matrix(m)
    assert second is not first
    assert not second[31,32] and first[31,32] > 0
    m.gadj_all[31][1] = (32,1.)
    assert matrix(m)[31,32] == first[31,32]


def test_same_concatenated_destinations_different_boundaries(tmp_path):
    m = mutable_fixture(tmp_path)
    m.gadj_all[31] = [(30,1.),(32,1.)]
    m.gadj_all[32] = [(31,1.),(33,1.)]
    first = matrix(m)
    m.gadj_all[32].insert(0,m.gadj_all[31].pop())
    second = matrix(m)
    assert first is not second
    assert first[31,32] and not second[31,32]


def test_coordinates_edited_in_place_change_lengths(tmp_path):
    m = mutable_fixture(tmp_path)
    first = matrix(m)
    m.gy[31] += .5
    second = matrix(m)
    assert second is not first
    assert second[30,31] > first[30,31]


def test_outside_node_ids_never_alias_valid_endpoints(tmp_path):
    m = mutable_fixture(tmp_path)
    first = matrix(m)
    m.gadj_all[31] = [(30,1.),(32,1.),(-1,1.),(190,1.)]
    second = matrix(m)
    assert second is not first
    assert (first != second).nnz == 0
