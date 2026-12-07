"""Тесты «дашборд сам достаёт данные».

На чужом хостинге файла выгрузки нет — он большой и устаревает, и в
репозиторий ему не место. Поэтому приложение умеет собрать данные само, если
в секретах хостинга лежит токен приложения hh.ru.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app import dashboard


class TestToken:
    """Токен берётся из окружения или из секретов хостинга."""

    def test_из_окружения(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("HH_TOKEN", "токен-из-окружения")
        assert dashboard.token_from_secrets() == "токен-из-окружения"

    def test_без_токена_ничего(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("HH_TOKEN", raising=False)
        # Секретов на машине разработчика нет — и это не должно быть ошибкой.
        assert dashboard.token_from_secrets() in (None, "")


class TestResolveData:
    """Откуда берутся данные."""

    def test_файл_рядом_используется_без_сети(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        dump = tmp_path / "vacancies.json"
        dump.write_text("[]", encoding="utf-8")
        monkeypatch.setenv("VACANCY_DASHBOARD_DATA", str(dump))
        monkeypatch.setenv("HH_TOKEN", "токен")

        path, is_real, note = dashboard.resolve_data()

        assert is_real is True
        assert path == dump
        assert "Данные" in note

    def test_без_файла_собираются_по_токену(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("VACANCY_DASHBOARD_DATA", str(tmp_path / "нет-такого.json"))
        monkeypatch.setenv("HH_TOKEN", "токен")
        # Сбор пишет в файл выгрузки — подменяем путь, чтобы тест не затирал
        # настоящую выгрузку.
        target = tmp_path / "raw" / "vacancies.json"
        monkeypatch.setattr(dashboard, "RAW_DEFAULT", target)
        monkeypatch.setattr(
            dashboard,
            "collect_live",
            lambda _token, _pages: [{"id": "1", "name": "Тест"}],
        )

        path, is_real, note = dashboard.resolve_data()

        assert is_real is True
        assert path == target
        assert target.exists()
        assert "собрана при открытии" in note

    def test_без_файла_и_без_токена_показывается_фикстура(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("VACANCY_DASHBOARD_DATA", str(tmp_path / "нет-такого.json"))
        monkeypatch.delenv("HH_TOKEN", raising=False)

        path, is_real, note = dashboard.resolve_data()

        assert is_real is False
        assert path == dashboard.FIXTURE
        # В тексте должно быть сказано, что числа из фикстуры использовать
        # нельзя, — иначе это просто молчание.
        assert "нельзя" in note

    def test_ошибка_сбора_не_ломает_страницу(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from vacancy_dashboard import collect

        monkeypatch.setenv("VACANCY_DASHBOARD_DATA", str(tmp_path / "нет-такого.json"))
        monkeypatch.setenv("HH_TOKEN", "токен")

        def падает(token: str, pages: int) -> list[dict]:
            raise collect.CollectError("hh.ru не отвечает")

        monkeypatch.setattr(dashboard, "collect_live", падает)

        path, is_real, note = dashboard.resolve_data()

        assert is_real is False
        assert "не удалось" in note
