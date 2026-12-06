"""
Number check for grounded LLM summaries (Tasks 2, 5, 8).
Owner: Andrew Cross (C)

Contract:
    check_numbers(summary_text, rows) -> (passed: bool, bad_numbers: list)
        Every number in summary_text must appear in the rows that were sent to the LLM
        (allow for rounding, percentages and ratios).

The rule
--------
A number in the summary passes if it can be read off the data in one of these ways:
  1. It is a value from the rows, possibly rounded:     data 12.47 -> "12.5" or "12" pass.
  2. It is a share written as a percentage:             data 0.153 -> "15.3%" or "15%" pass.
  3. It is a ratio written as a percentage change:      data 1.24  -> "24%" (as in "24% higher")
                                                        data 0.80  -> "20%" (as in "20% lower").
"Rounded" means the summary number equals the data value rounded to as many decimals as the
summary shows, so "12.5" does not pass for 12.41. Anything else (a number the model made up,
or one it worked out itself, such as a sum of two rows) fails.

Not checked: numbered-list markers at the start of a line ("1.", "2)"), which are layout, not
facts. The caller can pass extra_allowed for numbers that come from the request rather than the
rows, for example the years 2022-2024 that describe the data window.
"""
import json
import math
import re

# A number as it appears in prose: 1,234  12  12.5  .5   (the sign is ignored; "fell 12%" and
# "-12%" both describe the same value, and a dash is often a range or a hyphen, as in 2022-2024).
NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)?(\.\d+)?(?![\w])")
LIST_MARKER = re.compile(r"^\s*\d+[.)]\s+", flags=re.M)
# Some models (gpt-oss-120b among them) group thousands with a no-break or thin space, or a
# full-width comma, instead of a plain comma: "1\u202f044.3". Without this, "1" and "044.3" would
# be read as two numbers and a correct summary rejected. Only these characters are joined, and
# only when exactly three digits follow, so "2022 2023" or "5 100" with a normal space are untouched.
GROUP_SEP = re.compile(r"(?<=\d)[\u00a0\u2007\u2009\u202f\uff0c](?=\d{3}(?!\d))")


def _numbers_in_text(text):
    """All numbers in a piece of text, as (as_written, value, decimals)."""
    found = []
    text = GROUP_SEP.sub("", text or "")
    for m in NUMBER.finditer(text):
        whole, frac = m.group(1), m.group(2)
        if not whole and not frac:
            continue
        written = (whole or "") + (frac or "")
        decimals = len(frac) - 1 if frac else 0
        found.append((written, float(written.replace(",", "")), decimals))
    return found


def _values(obj):
    """Every number inside the rows, wherever it is: numeric cells and numbers inside strings."""
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        if math.isfinite(obj):
            yield float(obj)
    elif isinstance(obj, str):
        for _, value, _ in _numbers_in_text(obj):
            yield value
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _values(v)
    elif isinstance(obj, (list, tuple, set)):
        for v in obj:
            yield from _values(v)
    elif hasattr(obj, "to_dict"):                      # a pandas DataFrame or Series
        yield from _values(json.loads(obj.to_json(orient="records" if hasattr(obj, "columns")
                                                  else "values")))
    else:
        try:
            yield float(obj)                           # numpy numbers and the like
        except (TypeError, ValueError):
            return


def _readings(value):
    """The ways a single data value may legitimately appear in a summary (rules 1-3 above)."""
    v = abs(value)
    out = {v}
    if 0 < v <= 1:                 # a share: 0.153 -> 15.3 %
        out.add(v * 100)
    if 0 < v < 10 and v != 1:      # a ratio: 1.24 -> 24 % higher, 0.80 -> 20 % lower
        out.add(abs(v - 1) * 100)
    return out


def _matches(target, decimals, allowed):
    # The summary number matches a data value if the value, rounded to the summary's number of
    # decimals, gives the summary number (either rounding direction at the .5 boundary).
    half_step = 0.5 * 10 ** (-decimals) + 1e-9
    return any(abs(a - target) <= half_step for a in allowed)


def check_numbers(summary_text, rows, extra_allowed=()):
    """Return (passed, bad_numbers): bad_numbers lists every number not backed by the rows."""
    allowed = set()
    for value in _values(rows):
        allowed |= _readings(value)
    allowed |= {abs(float(x)) for x in extra_allowed}

    text = LIST_MARKER.sub("", summary_text or "")
    bad = [written for written, value, decimals in _numbers_in_text(text)
           if not _matches(value, decimals, allowed)]
    return (not bad), bad
