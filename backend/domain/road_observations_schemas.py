from typing import Annotated

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints, model_validator

NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class RecordRun(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: NonEmptyText
    route: NonEmptyText
    rack_type: NonEmptyText
    load_kg: FiniteFloat
    rms: FiniteFloat
    sensor_ref: NonEmptyText


class VerifyRun(BaseModel):
    model_config = ConfigDict(extra="forbid")
    observation: Annotated[
        NonEmptyText | None,
        Field(validation_alias=AliasChoices('observation', 'observation_code', 'code', 'run')),
    ] = None
    sensor_ref: Annotated[
        NonEmptyText | None,
        Field(validation_alias=AliasChoices('sensor_ref', 'sensor', 'sensor_code', 'instrument_ref', 'record_ref')),
    ] = None
    load_kg: FiniteFloat | None = Field(
        default=None,
        validation_alias=AliasChoices('load_kg', 'new_load_kg', 'corrected_load_kg', 'load'),
    )
    rms: FiniteFloat | None = Field(
        default=None,
        validation_alias=AliasChoices('rms', 'new_rms', 'corrected_rms', 'rms_value'),
    )

    @model_validator(mode='after')
    def require_identifier(self):
        if not (self.observation or self.sensor_ref):
            raise ValueError('请提供观察编号或仪器记录号')
        return self


class CorrectRun(BaseModel):
    model_config = ConfigDict(extra="ignore")
    sensor_ref: Annotated[
        NonEmptyText | None,
        Field(validation_alias=AliasChoices('sensor_ref', 'sensor', 'sensor_code', 'instrument_ref', 'record_ref')),
    ] = None
    observation: Annotated[
        NonEmptyText | None,
        Field(validation_alias=AliasChoices('observation', 'observation_code', 'code')),
    ] = None
    load_kg: Annotated[
        FiniteFloat | None,
        Field(validation_alias=AliasChoices('load_kg', 'new_load_kg', 'corrected_load_kg', 'load')),
    ] = None
    rms: Annotated[
        FiniteFloat | None,
        Field(validation_alias=AliasChoices('rms', 'new_rms', 'corrected_rms', 'rms_value')),
    ] = None
    verified: bool | None = None
    verify: bool | None = None


class CorrectBatch(BaseModel):
    model_config = ConfigDict(extra="ignore")
    items: list[CorrectRun] | None = None
    corrections: list[CorrectRun] | None = None
    runs: list[CorrectRun] | None = None
    observations: list[NonEmptyText] | None = None
    sensor_refs: list[NonEmptyText] | None = None
    codes: list[NonEmptyText] | None = None
    verified: bool | None = None
    verify: bool | None = None


class VerifyBatch(BaseModel):
    model_config = ConfigDict(extra="ignore")
    items: list[VerifyRun] | None = None
    runs: list[VerifyRun] | None = None
    observations: list[NonEmptyText] | None = None
    sensor_refs: list[NonEmptyText] | None = None
    codes: list[NonEmptyText] | None = None
