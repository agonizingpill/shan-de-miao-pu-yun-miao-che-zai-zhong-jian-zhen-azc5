from typing import Annotated

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints, model_validator

NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class FitLoad(BaseModel):
    model_config = ConfigDict(extra="forbid")
    truck: NonEmptyText | None = None
    route: NonEmptyText | None = None
    cycle: NonEmptyText | None = None
    rms_goal: FiniteFloat | None = None
    code: Annotated[
        NonEmptyText | None,
        Field(validation_alias=AliasChoices('code', 'fit_code', 'order_code', 'fit_order_code')),
    ] = None
    token: Annotated[
        NonEmptyText | None,
        Field(validation_alias=AliasChoices('token', 'fit_token', 'order_token', 'id', 'fit', 'fit_id', 'order', 'fit_order')),
    ] = None

    @model_validator(mode='after')
    def require_new_fit_fields_unless_retrying(self):
        if self.token or (self.code and not (self.truck and self.route and self.cycle)):
            return self
        missing = [name for name in ('truck', 'route', 'cycle', 'rms_goal')
                   if getattr(self, name) is None]
        if missing:
            raise ValueError('新试算需完整填写车架、路线、班次和试车指标；重试请提供原 token')
        return self


class ConfirmLoad(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: NonEmptyText
    token: NonEmptyText


class RetryFit(BaseModel):
    model_config = ConfigDict(extra="ignore")
    token: Annotated[
        NonEmptyText | None,
        Field(validation_alias=AliasChoices('token', 'fit_token', 'order_token', 'id', 'fit', 'fit_id', 'order', 'fit_order')),
    ] = None
    code: Annotated[
        NonEmptyText | None,
        Field(validation_alias=AliasChoices('code', 'fit_code', 'order_code', 'fit_order_code')),
    ] = None


class FitDetail(BaseModel):
    model_config = ConfigDict(extra="ignore")
    token: Annotated[
        NonEmptyText | None,
        Field(validation_alias=AliasChoices('token', 'fit_token', 'order_token', 'id', 'fit', 'fit_id', 'order', 'fit_order')),
    ] = None
    code: Annotated[
        NonEmptyText | None,
        Field(validation_alias=AliasChoices('code', 'advisory', 'advisory_code', 'fit_code', 'order_code')),
    ] = None
