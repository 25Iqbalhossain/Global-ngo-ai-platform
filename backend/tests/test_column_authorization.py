"""Regression coverage for explicit SQLite column grants."""
import sqlite3
import pytest
from gateway.byodb import run_sqlite_query, TableNotAuthorized

@pytest.fixture
def source(tmp_path):
    path = tmp_path / 'source.sqlite'
    with sqlite3.connect(path) as db:
        db.executescript("CREATE TABLE people(name TEXT, email TEXT); INSERT INTO people VALUES ('A', 'private');")
    return path

def test_allowed_column(source):
    assert run_sqlite_query(source, 'SELECT name FROM people', ['people'], 2, 10, {'people': ['name']}) == (['name'], [{'name': 'A'}])

@pytest.mark.parametrize('sql', ['SELECT email FROM people', 'SELECT * FROM people', 'SELECT name FROM people WHERE email = \'private\'', 'SELECT email AS name FROM people', 'SELECT (SELECT email FROM people)'])
def test_denied_column(source, sql):
    with pytest.raises(TableNotAuthorized):
        run_sqlite_query(source, sql, ['people'], 2, 10, {'people': ['name']})

def test_empty_grants(source):
    with pytest.raises(TableNotAuthorized):
        run_sqlite_query(source, 'SELECT name FROM people', ['people'], 2, 10, {})
