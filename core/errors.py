"""Jerarquia de excepciones del nucleo (SDD, seccion 7.1).

Cada excepcion lleva el formato `{codigo, mensaje, etapa, causa, accion}` de la
especificacion de API. Los nombres evitan los de Python (`FileNotFoundError`).
"""

from __future__ import annotations

from typing import Any


class OrthosisError(Exception):
    """Base de todas las excepciones del proyecto; no se lanza directamente."""

    code: str = "ERROR_ALGORITMO"
    http_status: int = 500

    def __init__(
        self,
        message: str,
        *,
        stage: str | None = None,
        cause: str | None = None,
        action: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.stage = stage
        self.cause = cause
        self.action = action

    def to_dict(self) -> dict[str, Any]:
        """Formato `ApiError`: los campos que no aplican van como `None`."""
        return {
            "codigo": self.code,
            "mensaje": self.message,
            "etapa": self.stage,
            "causa": self.cause,
            "accion": self.action,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "OrthosisError":
        """Recrea la excepcion enviada como dato por el proceso trabajador."""
        error_cls = ERROR_BY_CODE.get(str(data.get("codigo")), AlgorithmError)
        return error_cls(
            str(data.get("mensaje", "")),
            stage=data.get("etapa"),
            cause=data.get("causa"),
            action=data.get("accion"),
        )


class StlNotBinaryError(OrthosisError):
    code = "STL_NO_BINARIO"
    http_status = 422


class PathNotFoundError(OrthosisError):
    code = "ARCHIVO_NO_ENCONTRADO"
    http_status = 404


class NoOrthosisError(OrthosisError):
    code = "SIN_ORTESIS"
    http_status = 404


class ResultNotAvailableError(OrthosisError):
    code = "RESULTADO_NO_DISPONIBLE"
    http_status = 404


class TaskNotFoundError(OrthosisError):
    code = "TAREA_NO_ENCONTRADA"
    http_status = 404


class ParameterOutOfRangeError(OrthosisError):
    code = "PARAMETRO_FUERA_DE_RANGO"
    http_status = 422


class InvalidConfigError(OrthosisError):
    code = "CONFIGURACION_INVALIDA"
    http_status = 422


class FingerprintMismatchError(OrthosisError):
    code = "HUELLA_DISTINTA"
    http_status = 409


class TargetExistsError(OrthosisError):
    code = "ARCHIVO_EXISTE"
    http_status = 409


class TaskInProgressError(OrthosisError):
    code = "TAREA_EN_CURSO"
    http_status = 409


class BlockingRuleError(OrthosisError):
    code = "REGLA_BLOQUEANTE"
    http_status = 422


class AlgorithmError(OrthosisError):
    code = "ERROR_ALGORITMO"
    http_status = 500


class InvalidTrimError(OrthosisError):
    code = "RECORTE_INVALIDO"
    http_status = 422


class ImpossibleFillError(OrthosisError):
    code = "RELLENO_IMPOSIBLE"
    http_status = 422


class StageCancelled(OrthosisError):
    """El disenador cancelo la tarea; se publica como evento, no como error HTTP."""

    code = "TAREA_CANCELADA"
    http_status = 0


ERROR_BY_CODE: dict[str, type[OrthosisError]] = {
    cls.code: cls
    for cls in (
        StlNotBinaryError,
        PathNotFoundError,
        NoOrthosisError,
        ResultNotAvailableError,
        TaskNotFoundError,
        ParameterOutOfRangeError,
        InvalidConfigError,
        FingerprintMismatchError,
        TargetExistsError,
        TaskInProgressError,
        BlockingRuleError,
        AlgorithmError,
        InvalidTrimError,
        ImpossibleFillError,
        StageCancelled,
    )
}
