# cn_valid_codes.csv

The CN nomenclature changes every year (Annex I to Council Regulation (EEC) No 2658/87, replaced annually by a
Commission Implementing Regulation). Load the 8-digit codes you use from the official source, for example by
looking each one up in TARIC (https://ec.europa.eu/taxation_customs/dds2/taric/) or the current CN regulation:

    code,description,source,version
    73181595,"<description as published>","CN 2026 (Implementing Regulation ...)","looked up in TARIC on 2026-11-27"

Until a code is listed here, TraceTonne reports scope at heading level only. A listed code is reported as
exact-code coverage; an 8-digit code missing from a non-empty list is reported as classification pending.
This file is deliberately shipped empty: codes are never guessed.
