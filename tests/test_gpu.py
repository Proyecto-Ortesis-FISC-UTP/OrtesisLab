"""Registro de si el calculo pesado tiene GPU CUDA."""

from __future__ import annotations

import logging

import core.algorithms.gpu as gpu


def test_gpu_capability_is_logged_once(caplog):
    gpu._reported = False
    caplog.set_level(logging.INFO, logger="ortesislab.gpu")
    gpu.report_gpu_capability()
    gpu.report_gpu_capability()
    assert len(caplog.records) == 1
    text = caplog.records[0].getMessage()
    assert "suavizado" in text
    assert "patronado" in text
    assert "habilitada" in text
