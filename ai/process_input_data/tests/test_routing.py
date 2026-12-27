"""The intake service: the shipped model reads the text, the hospital policy filters departments."""
from __future__ import annotations

import pytest

from process_input_data.app.config import settings
from process_input_data.app.model import IntakeModel
from process_input_data.app.routing_service import RoutingService
from process_input_data.app.schemas import RoutingRequest


@pytest.fixture(scope="module")
def service() -> RoutingService:
    model = IntakeModel()
    model.load(settings.intake_model_folder)
    return RoutingService(model, settings.departments_file)


def ask(service: RoutingService, text: str, **fields):
    return service.route(RoutingRequest(symptom_text=text, **fields))


def test_chest_pain_with_breathlessness_goes_to_emergency(service) -> None:
    result = ask(service, "Đau ngực bóp nghẹt kèm khó thở, vã mồ hôi", age=64, gender="MALE")
    assert result.is_red_flag and result.is_urgent
    assert result.recommendations[0].department_code == "ER"
    assert result.recommendations[0].clinic_room == "Phòng cấp cứu tổng hợp"
    assert result.requires_human_review
    assert 0 < result.red_flag.probability <= 1


def test_denied_seizure_is_not_an_emergency(service) -> None:
    assert not ask(service, "Tôi bị nổi mẩn ngứa ở tay, không co giật, không khó thở", age=30, gender="FEMALE").is_red_flag


def test_one_sided_numbness_is_an_emergency(service) -> None:
    result = ask(service, "Tê nửa người bên trái, nói ngọng, mới bị sáng nay", age=70, gender="MALE")
    assert result.is_red_flag
    assert result.red_flag.code == "SUDDEN_NEURO_DEFICIT"


def test_unaccented_text_is_read(service) -> None:
    assert ask(service, "dau nguc trai lan ra tay, kho tho, va mo hoi", age=58, gender="MALE").is_red_flag


def test_ordinary_complaint_gets_up_to_three_departments(service) -> None:
    result = ask(service, "Tôi ho kéo dài, khò khè và hơi khó thở khi leo cầu thang", age=36, gender="FEMALE", pregnancy_status="NO")
    assert not result.is_red_flag
    assert 1 <= len(result.recommendations) <= 3
    assert all(item.clinic_room.startswith("Phòng ") for item in result.recommendations)
    assert result.model_version.startswith("intake-")


def test_child_goes_to_pediatrics_first(service) -> None:
    result = ask(service, "Bé bị ho và sốt nhẹ hai ngày", age=8, gender="MALE")
    assert result.recommendations[0].department_code == "PED"
    assert result.recommendations[0].clinic_room.startswith("Phòng khám nhi")


def test_a_man_is_never_sent_to_obstetrics(service) -> None:
    result = ask(service, "Đau bụng dưới, ra khí hư", age=30, gender="MALE")
    assert all(item.department_code != "OBGYN" for item in result.recommendations)


def test_short_text_without_age_is_answered(service) -> None:
    result = ask(service, "sốt")
    assert result.recommendations
    assert all(item.department_code != "PED" for item in result.recommendations)


def test_only_departments_with_open_rooms_are_offered(service) -> None:
    result = ask(service, "Mắt đỏ, cộm, chảy nước mắt", age=40, available_department_codes=["GENERAL", "ENT"])
    assert {item.department_code for item in result.recommendations} <= {"GENERAL", "ENT"}
