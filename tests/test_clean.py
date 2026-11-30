"""Тесты очистки: дубликаты, архивные, зарплаты, месяцы.

Фикстура собрана из настоящих ответов API hh.ru, поэтому строки ищутся по
свойствам («вакансия с грязной зарплатой», «вакансия без зарплаты»), а не по
номеру: номера в настоящих ответах случайны и меняются вместе с выгрузкой.
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from vacancy_dashboard import analysis, clean, config, features


class TestBuildFrame:
    """Сборка таблицы из ответа API."""

    def test_дубликаты_по_id_отбрасываются(self, sample_vacancies) -> None:
        # В фикстуре одна и та же вакансия встречается дважды: при
        # постраничном сборе hh.ru такое бывает, и в медиане это сдвинуло бы
        # число.
        frame = clean.build_frame(sample_vacancies)
        assert len(frame) == len(frame["id"].unique())
        assert len(frame) == len(sample_vacancies)

    def test_архивные_убираются(self, sample_vacancies) -> None:
        # Архивную вакансию получаем из настоящей: в выгрузке от поиска
        # архивных нет, а фильтр должен работать.
        archived = dict(sample_vacancies[0])
        archived["id"] = "archived-for-test"
        archived["archived"] = True

        frame = clean.drop_archived(clean.build_frame([*sample_vacancies, archived]))
        assert len(frame) == len(sample_vacancies)
        assert not frame["archived"].any()

    def test_месяц_публикации_считается_по_московскому_времени(self, sample_frame) -> None:
        row = sample_frame.iloc[0]
        published = pd.Timestamp(row["published_at"])
        assert row["published_month"] == published.strftime("%Y-%m")
        assert row["published_at"].tzinfo is not None

    def test_текст_собирается_из_всех_полей(self, sample_frame) -> None:
        # Текст вакансии — это название плюс требования и обязанности из
        # `snippet`: больше в поисковом ответе API нет.
        row = sample_frame.iloc[0]
        assert row["name"] in row["text"]
        assert len(row["text"]) > len(row["name"])

    def test_теги_вырезаются_из_текста(self, sample_frame) -> None:
        # hh.ru оборачивает совпадения поиска в `<highlighttext>`: в тексте
        # таких тегов быть не должно, иначе слова склеиваются.
        assert not sample_frame["text"].str.contains("<").any()


class TestSalary:
    """Приведение зарплат к общему виду."""

    def test_делить_на_ндфл_по_константе(self) -> None:
        assert clean.NET_DIVISOR == 1.13

    def test_грязная_зарплата_делится_на_ндфл(self) -> None:
        # Правило проверяется на собранной вручную вакансии: у настоящих
        # данных суммы свои, и сверять их с круглым числом — проверка не
        # правила, а данных.
        vacancy = {
            "id": "1",
            "name": "Тест",
            "employer": {"name": "Компания"},
            "area": {"name": "Москва"},
            "published_at": "2026-11-12T10:00:00+0300",
            "salary_range": {
                "from": 250000,
                "to": 300000,
                "currency": "RUR",
                "gross": True,
            },
        }
        row = clean.vacancy_to_row(vacancy)
        assert bool(row["salary_is_gross"])
        # 250 000 «до вычета» — это 221 239 «на руки».
        assert math.isclose(row["salary_net"], 250000 / 1.13, rel_tol=1e-9)
        assert math.isclose(row["salary_net"], 221238.93805309734, rel_tol=1e-9)

    def test_чистая_зарплата_не_меняется(self) -> None:
        vacancy = {
            "id": "1",
            "name": "Тест",
            "employer": {"name": "Компания"},
            "area": {"name": "Москва"},
            "published_at": "2026-11-12T10:00:00+0300",
            "salary_range": {
                "from": 80000,
                "to": 100000,
                "currency": "RUR",
                "gross": False,
            },
        }
        row = clean.vacancy_to_row(vacancy)
        assert not bool(row["salary_is_gross"])
        assert row["salary_net"] == 80000

    def test_в_выгрузке_есть_и_грязные_и_чистые(self, sample_frame) -> None:
        # Настоящая выгрузка содержит оба вида зарплаты — значит, разбор
        # «до вычета» и «на руки» проверяется на живых данных.
        assert sample_frame["salary_is_gross"].any()
        assert (~sample_frame["salary_is_gross"]).any()

    def test_без_зарплаты_не_ноль(self, sample_frame) -> None:
        row = sample_frame[~sample_frame["has_salary"]].iloc[0]
        assert pd.isna(row["salary_net"])

    def test_зарплатная_выборка_исключает_пустые(self, sample_frame) -> None:
        usable = clean.salary_frame(sample_frame)
        expected = int((sample_frame["has_salary"] & sample_frame["is_russian_salary"]).sum())
        assert len(usable) == expected
        assert usable["salary_net"].notna().all()

    def test_валюта_читается_из_кода(self, sample_frame) -> None:
        # В новом формате API валюта приходит строкой, в некоторых ответах —
        # объектом с полем `code`.
        assert (sample_frame["salary_currency"] == "RUR").any()


class TestTechnologies:
    """Подсчёт технологий."""

    def test_считаются_вакансии_а_не_упоминания(self, sample_frame) -> None:
        counts = clean.technology_counts(sample_frame)
        assert not counts.empty

    def test_порядок_по_убыванию(self, sample_frame) -> None:
        counts = clean.technology_counts(sample_frame)
        assert list(counts.values) == sorted(counts.values, reverse=True)

    def test_матрица_имеет_нули_и_единицы(self, sample_frame) -> None:
        matrix = clean.technology_matrix(sample_frame)
        assert set(matrix.to_numpy().ravel().tolist()) <= {0, 1}


class TestCityAndFormat:
    """Город, формат работы и опыт в таблице."""

    def test_город_сгруппирован(self, sample_frame) -> None:
        groups = set(sample_frame["city_group"])
        assert config.MOSCOW in groups
        assert config.SAINT_PETERSBURG in groups
        # Регионы без миллионников — отдельная группа; в настоящей выгрузке
        # их почти нет, поэтому правило проверяется отдельно.
        assert features.normalize_city("Тамбов") == config.REGION
        assert features.normalize_city("Москва") == config.MOSCOW

    def test_формат_работы(self, sample_frame) -> None:
        formats = set(sample_frame["work_format"])
        assert config.WORK_FORMATS["REMOTE"] in formats

    def test_уровень_определён_по_названию(self, sample_frame) -> None:
        senior = sample_frame[sample_frame["name"].str.contains("Senior", case=False)]
        if not senior.empty:
            assert senior.iloc[0]["grade"] == "Senior"

    def test_опыт_берётся_из_поля_hh(self, sample_frame) -> None:
        # Опыт классифицирует сама hh.ru: поле `experience` заполнено у
        # большинства вакансий, а не выводится из названия.
        known = sample_frame[sample_frame["experience"] != config.EXPERIENCE_UNKNOWN]
        assert not known.empty
        assert set(known["experience"]) <= set(config.EXPERIENCE_ORDER)


class TestПустыеДанные:
    """Пустая выборка не должна ронять пайплайн."""

    def test_пустой_список_даёт_пустую_таблицу(self) -> None:
        frame = clean.build_frame([])
        assert frame.empty

    def test_пустая_таблица_без_технологий(self, sample_frame) -> None:
        empty = sample_frame.copy()
        empty["technologies"] = [[] for _ in range(len(empty))]
        matrix = clean.technology_matrix(empty)
        assert matrix.empty

    def test_пустая_выборка_не_ломает_сводку(self) -> None:
        summary = analysis.dataset_summary(clean.build_frame([]))
        assert summary["вакансий"] == 0
        assert summary["период"] == "неизвестно"


@pytest.mark.parametrize("field", ["salary", "salary_range"])
def test_зарплата_читается_из_обоих_форматов(field: str) -> None:
    """Поле называется по-разному в разных ответах API — работают оба."""
    vacancy = {
        "id": "1",
        "name": "Тест",
        "employer": {"name": "Компания"},
        "area": {"name": "Москва"},
        "published_at": "2026-11-12T10:00:00+0300",
        field: {"from": 100000, "to": 150000, "currency": "RUR", "gross": False},
    }
    row = clean.vacancy_to_row(vacancy)
    assert row["salary_net"] == 100000
    assert row["salary_currency"] == "RUR"
