"""Общие фикстуры тестов.

Фикстура в `fixtures/vacancies_sample.json` собрана из **настоящих** ответов
API hh.ru: несколько вакансий из выгрузки, урезанные до полей, которые читает
код. Раньше фикстура была написана вручную «по форме ответа API» — и потому
повторяла наши предположения, а не реальность: тесты были зелёными, пока
разбор зарплат не работал на живых данных.

Тесты не ходят в сеть: рыночные числа этого проекта берутся из настоящей
выгрузки, а фикстура нужна только для проверки разбора.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def sample_vacancies() -> list[dict[str, Any]]:
    """Список вакансий из фикстуры — как приходит от API."""
    path = FIXTURES_DIR / "vacancies_sample.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def sample_frame(sample_vacancies: list[dict[str, Any]]):
    """Готовая таблица по фикстуре, без архивных вакансий."""
    from vacancy_dashboard import clean

    return clean.drop_archived(clean.build_frame(sample_vacancies))


@pytest.fixture(scope="session")
def sample_count(sample_vacancies: list[dict[str, Any]]) -> int:
    """Сколько записей в фикстуре.

    Число не зашито в тестах: фикстура пересобирается из настоящей выгрузки,
    и зашитое число разъехалось бы с ней при первом же обновлении.
    """
    return len(sample_vacancies)
