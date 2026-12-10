"""Subscription licences: signed licence files checked on this PC, with no internet.

``ed25519`` checks signatures, ``machine`` makes this PC's machine code, ``licence`` reads
and writes licence files, ``keys`` holds the public keys this program trusts. The rules
(trial, end date, read-only mode) live in :mod:`app.services.licence_service`.
"""
