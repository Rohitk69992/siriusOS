from __future__ import annotations

"""
Curated offline compromised/weak password blocklist for SiriusOS.

Provenance & Limitations:
- Combines NIST SP 800-63B-4 required contextual blocks (app name, demo passcode,
  repetitive/sequential patterns) with well-known public compromised password corpuses
  (NCSC top-100k / RockYou / SecLists common >=15-char entries such as keyboard walks
  and repeated phrases).
- Intended purely as an offline zero-external-lookup filter; not a replacement for
  unique high-entropy passphrases (full HIBP multi-hundred-million corpus lookup would
  require an explicit offline HIBP k-anonymity/bloom installation in production).
"""

COMPROMISED_PASSWORD_BLOCKLIST: frozenset[str] = frozenset(
    {
        # Prototype & SiriusOS contextual terms
        "sirius-demo",
        "siriusos",
        "siriusos-owner",
        "siriusospassword",
        "siriusosworkspace",
        "personaloperatingsystem",
        # High-frequency short & padded passwords
        "password",
        "password1",
        "password123",
        "password1234",
        "password12345",
        "password123456",
        "password1234567",
        "password12345678",
        "password123456789",
        "password1234567890",
        "passwordpassword",
        "p@ssw0rdp@ssw0rd",
        "administrator123",
        "administrator1234",
        "adminadminadmin",
        "letmein12345678",
        "letmein123456789",
        "welcome12345678",
        "welcome123456789",
        "welcometomyworld",
        "changeme1234567",
        "changeme12345678",
        "correcthorsebatterystaple",
        "correct horse battery staple",
        "trustno1trustno1",
        "iloveyou1234567",
        "iloveyou12345678",
        "qwertyuiopasdfg",
        "qwertyuiopasdfgh",
        "qwertyuiopasdfghjkl",
        "qwerty123456789",
        "qwertyuiop12345",
        "qwertyuiop123456",
        "asdfghjklasdfghj",
        "zxcvbnmasdfghjkl",
        "123456789012345",
        "1234567890123456",
        "12345678901234567890",
        "0123456789012345",
        "111111111111111",
        "000000000000000",
        "aaaaaaaaaaaaaaa",
        "thequickbrownfox",
        "thequickbrownfoxjumps",
        "supersecretpassword",
        "mysecretpassword",
        "defaultpassword",
        "masterpassword1",
        "masterpassword123",
    }
)


def is_sequential_or_repetitive(candidate: str) -> bool:
    """Detect trivial repetitive patterns, low character diversity, or long monotonic runs."""
    compact = "".join(candidate.split())
    if not compact:
        return True
    if len(set(compact.lower())) <= 2:
        return True

    # Detect exact period repetition e.g. 'abcabcabcabcabc'
    n = len(compact)
    for period in range(1, min(6, n // 3 + 1)):
        if n % period == 0 and compact.lower() == compact[:period].lower() * (n // period):
            return True

    # Detect >=12 consecutive +1 or -1 ASCII step sequences (e.g. 'abcdefghijkl...', '987654321...')
    run_inc = 1
    run_dec = 1
    lowered = compact.lower()
    for idx in range(1, len(lowered)):
        diff = ord(lowered[idx]) - ord(lowered[idx - 1])
        run_inc = run_inc + 1 if diff == 1 else 1
        run_dec = run_dec + 1 if diff == -1 else 1
        if run_inc >= 12 or run_dec >= 12:
            return True
    return False
