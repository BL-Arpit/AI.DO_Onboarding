"""Shared label parsing; preserves the original cheque/passbook scan order."""

import re


def _extract_label_value(
    lines: list[str],
    labels: list[str],
) -> str | None:

    for index, line in enumerate(lines):
        for label in labels:

            match = re.match(
                rf"^\s*{re.escape(label)}" rf"\s*(?::|-)?\s*(.*)$",
                line,
                re.IGNORECASE,
            )

            if not match:
                continue

            inline_value = match.group(1).strip()

            if inline_value:
                return inline_value

            if index + 1 < len(lines):
                next_value = lines[index + 1].strip()

                if next_value:
                    return next_value

    return None
