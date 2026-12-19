from app.services import ratelimit_logic as rl


def test_windows_are_aligned_and_retry_after_is_positive():
    assert rl.window_start(1000, 900) == 900
    assert rl.window_start(900, 900) == 900
    assert rl.retry_after(1000, 900) == 800
    assert rl.retry_after(900, 900) == 900
    assert all(1 <= rl.retry_after(t, 900) <= 900 for t in range(900, 1800, 37))


def test_limit_is_exclusive_of_the_allowed_count():
    rule = rl.Rule(5, 60)
    assert [rl.is_limited(n, rule) for n in (1, 5, 6)] == [False, False, True]


def test_keys_are_stable_case_insensitive_and_do_not_contain_the_input():
    a = rl.limiter_key("login_ip_email", "203.0.113.9", "Student@Example.com")
    assert a == rl.limiter_key("login_ip_email", "203.0.113.9", " student@example.com ")
    assert len(a) == 64 and "example" not in a and "203" not in a


def test_keys_differ_by_rule_and_by_input_and_parts_cannot_be_shifted():
    assert rl.limiter_key("a", "x") != rl.limiter_key("b", "x")
    assert rl.limiter_key("a", "x") != rl.limiter_key("a", "y")
    assert rl.limiter_key("a", "xy", "z") != rl.limiter_key("a", "x", "yz")


def test_every_rule_is_sane():
    for name, rule in rl.RULES.items():
        assert rule.limit >= 1 and 60 <= rule.window_seconds <= 86400, name


def test_login_cannot_be_used_to_lock_a_student_out_quickly():
    # Someone else typing wrong passwords for an account is stopped per place, not per account.
    assert rl.RULES["login_email"].limit >= 4 * rl.RULES["login_ip_email"].limit
    assert rl.RULES["login_ip_email"].limit <= 5
