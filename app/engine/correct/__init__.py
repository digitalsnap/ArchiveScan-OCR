"""Automatic correction of words the OCR was unsure of (yellow words).

A dictionary rule does most of the work: a word is changed only when exactly one real word
is one typical OCR misreading away ("rn" read for "m", "0" for "o", and so on). When several
real words fit, a small language model (optional pack) picks one of them or keeps the OCR
reading; it can never write a word of its own. Guard rails check every change.

The word lists come from the Tesseract language files the program already ships, plus the
page's own confident words and words from approved records.
"""
