from bank import interbank


def test_both_banks_get_the_same_fresh_key():
    keys = set()
    for _ in range(2):
        message, state = interbank.initiate()
        reply, partner_key = interbank.respond(message)
        our_key = interbank.complete(state, reply)
        assert our_key == partner_key
        assert len(our_key) == 32
        keys.add(our_key)
    assert len(keys) == 2


def test_an_altered_reply_never_gives_a_matching_key():
    message, state = interbank.initiate()
    reply, partner_key = interbank.respond(message)
    for position in (1, len(reply) // 2, len(reply) - 1):
        changed = bytearray(reply)
        changed[position] ^= 1
        try:
            assert interbank.complete(state, bytes(changed)) != partner_key
        except ValueError:
            pass


def test_an_outsider_cannot_finish_the_session():
    message, _ = interbank.initiate()
    _, other_state = interbank.initiate()
    reply, partner_key = interbank.respond(message)
    assert interbank.complete(other_state, reply) != partner_key
