-- Seed data di esempio per FossDot.
-- Gli UUID sono fissati per rendere riproducibili i dati durante lo sviluppo.

INSERT INTO users (id, email, display_name, idp_issuer, idp_subject)
VALUES
    (
        '11111111-1111-4111-8111-111111111111',
        'alice@example.com',
        'Alice',
        'https://keycloak.example.com/realms/fossdot',
        'alice-keycloak-subject'
    ),
    (
        '22222222-2222-4222-8222-222222222222',
        'bob@example.com',
        'Bob',
        'https://zitadel.example.com',
        'bob-zitadel-subject'
    )
ON CONFLICT (id) DO NOTHING;

INSERT INTO user_contexts (user_id, markdown_content)
VALUES
    (
        '11111111-1111-4111-8111-111111111111',
        '# Profilo di Alice' || E'\n\n' ||
        'Preferisce risposte brevi e in italiano.'
    ),
    (
        '22222222-2222-4222-8222-222222222222',
        '# Profilo di Bob' || E'\n\n' ||
        'Lavora soprattutto dal soggiorno.'
    )
ON CONFLICT (user_id) DO NOTHING;

INSERT INTO mcp_servers (id, user_id, name, transport, config, enabled)
VALUES
    (
        'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        '11111111-1111-4111-8111-111111111111',
        'Calendar',
        'streamable_http',
        '{"url": "http://calendar.example.com/mcp"}'::jsonb,
        true
    ),
    (
        'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
        '22222222-2222-4222-8222-222222222222',
        'Smart Home',
        'sse',
        '{"url": "http://smarthome.example.com/mcp"}'::jsonb,
        true
    )
ON CONFLICT (id) DO NOTHING;

INSERT INTO skills (id, user_id, name, trigger_phrase, definition, enabled)
VALUES
    (
        'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
        '11111111-1111-4111-8111-111111111111',
        'Promemoria',
        'ricordami',
        '{"description": "Crea e gestisce promemoria", "version": "1"}'::jsonb,
        true
    ),
    (
        'dddddddd-dddd-4ddd-8ddd-dddddddddddd',
        '22222222-2222-4222-8222-222222222222',
        'Controllo luci',
        'accendi',
        '{"description": "Controlla le luci domestiche", "version": "1"}'::jsonb,
        true
    )
ON CONFLICT (id) DO NOTHING;

INSERT INTO homes (id, owner_id, name)
VALUES
    (
        'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
        '11111111-1111-4111-8111-111111111111',
        'Casa di Alice'
    ),
    (
        'ffffffff-ffff-4fff-8fff-ffffffffffff',
        '22222222-2222-4222-8222-222222222222',
        'Casa di Bob'
    )
ON CONFLICT (id) DO NOTHING;

INSERT INTO rooms (id, home_id, name)
VALUES
    (
        '10000000-0000-4000-8000-000000000001',
        'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
        'Soggiorno'
    ),
    (
        '20000000-0000-4000-8000-000000000002',
        'ffffffff-ffff-4fff-8fff-ffffffffffff',
        'Studio'
    )
ON CONFLICT (id) DO NOTHING;

INSERT INTO devices (id, user_id, room_id, name, llm_config)
VALUES
    (
        '30000000-0000-4000-8000-000000000003',
        '11111111-1111-4111-8111-111111111111',
        '10000000-0000-4000-8000-000000000001',
        'FossDot Alice',
        '{"provider": "mock", "voice": "it_IT-paola-medium"}'::jsonb
    ),
    (
        '40000000-0000-4000-8000-000000000004',
        '22222222-2222-4222-8222-222222222222',
        '20000000-0000-4000-8000-000000000002',
        'FossDot Bob',
        '{"provider": "mock", "voice": "it_IT-paola-medium"}'::jsonb
    )
ON CONFLICT (id) DO NOTHING;

INSERT INTO conversation_messages (id, device_id, user_id, role, content, metadata)
VALUES
    (
        1,
        '30000000-0000-4000-8000-000000000003',
        '11111111-1111-4111-8111-111111111111',
        'user',
        'Che tempo farà domani?',
        '{"source": "microphone", "language": "it"}'::jsonb
    ),
    (
        2,
        '30000000-0000-4000-8000-000000000003',
        '11111111-1111-4111-8111-111111111111',
        'assistant',
        'Domani sarà sereno con temperature miti.',
        '{"provider": "mock", "latency_ms": 25}'::jsonb
    ),
    (
        3,
        '40000000-0000-4000-8000-000000000004',
        '22222222-2222-4222-8222-222222222222',
        'user',
        'Accendi la luce dello studio.',
        '{"source": "microphone", "language": "it"}'::jsonb
    )
ON CONFLICT (id) DO NOTHING;
