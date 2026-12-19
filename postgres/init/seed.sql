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
    ),
    (
        '33333333-3333-4333-8333-333333333333',
        'carol@example.com',
        'Carol',
        'https://authentik.example.com',
        'carol-authentik-subject'
    ),
    (
        '66666666-6666-4666-8666-666666666666',
        'trudy@example.com',
        'Trudy',
        'https://anonymous.example.com',
        'trudy-anonymous-subject'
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
    ),
    (
        '33333333-3333-4333-8333-333333333333',
        '# Profilo di Carol' || E'\n\n' ||
        'Preferisce comandi diretti e risposte concise.'
    ),
    (
        '66666666-6666-4666-8666-666666666666',
        '# Profilo di Trudy' || E'\n\n' ||
        'Gestisce più abitazioni e controlla spesso camere da letto e cucina.'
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
    ),
    (
        '55555555-5555-4555-8555-555555555555',
        '33333333-3333-4333-8333-333333333333',
        'Ufficio di Carol'
    ),
    (
        '77777777-7777-4777-8777-777777777777',
        '66666666-6666-4666-8666-666666666666',
        'Casa principale di Trudy'
    ),
    (
        '88888888-8888-4888-8888-888888888888',
        '66666666-6666-4666-8666-666666666666',
        'Casa vacanze di Trudy'
    )
ON CONFLICT (id) DO NOTHING;

INSERT INTO rooms (id, home_id, name)
VALUES
    (
        '10000000-0000-4000-8000-000000000001',
        'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
        'Soggiorno Alice'
    ),
    (
        '20000000-0000-4000-8000-000000000002',
        'ffffffff-ffff-4fff-8fff-ffffffffffff',
        'Studio Bob'
    ),
    (
        '10000000-0000-4000-8000-000000000003',
        'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
        'Camera da letto Alice'
    ),
    (
        '10000000-0000-4000-8000-000000000004',
        'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
        'Cucina Alice'
    ),
    (
        '20000000-0000-4000-8000-000000000005',
        'ffffffff-ffff-4fff-8fff-ffffffffffff',
        'Soggiorno Bob'
    ),
    (
        '20000000-0000-4000-8000-000000000006',
        'ffffffff-ffff-4fff-8fff-ffffffffffff',
        'Camera da letto Bob'
    ),
    (
        '50000000-0000-4000-8000-000000000001',
        '55555555-5555-4555-8555-555555555555',
        'Studio Carol'
    ),
    (
        '50000000-0000-4000-8000-000000000002',
        '55555555-5555-4555-8555-555555555555',
        'Coworking Carol'
    ),
    (
        '70000000-0000-4000-8000-000000000001',
        '77777777-7777-4777-8777-777777777777',
        'Soggiorno principale Trudy'
    ),
    (
        '70000000-0000-4000-8000-000000000002',
        '77777777-7777-4777-8777-777777777777',
        'Studio Trudy'
    ),
    (
        '80000000-0000-4000-8000-000000000001',
        '88888888-8888-4888-8888-888888888888',
        'Terrazza Trudy'
    ),
    (
        '80000000-0000-4000-8000-000000000002',
        '88888888-8888-4888-8888-888888888888',
        'Camera ospiti Trudy'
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
    ),
    (
        '30000000-0000-4000-8000-000000000005',
        '11111111-1111-4111-8111-111111111111',
        '10000000-0000-4000-8000-000000000003',
        'FossDot Alice Camera',
        '{"provider": "mock", "voice": "it_IT-paola-medium"}'::jsonb
    ),
    (
        '30000000-0000-4000-8000-000000000006',
        '11111111-1111-4111-8111-111111111111',
        '10000000-0000-4000-8000-000000000004',
        'FossDot Alice Cucina',
        '{"provider": "mock", "voice": "it_IT-paola-medium"}'::jsonb
    ),
    (
        '40000000-0000-4000-8000-000000000007',
        '22222222-2222-4222-8222-222222222222',
        '20000000-0000-4000-8000-000000000005',
        'FossDot Bob Soggiorno',
        '{"provider": "mock", "voice": "it_IT-paola-medium"}'::jsonb
    ),
    (
        '40000000-0000-4000-8000-000000000008',
        '22222222-2222-4222-8222-222222222222',
        '20000000-0000-4000-8000-000000000006',
        'FossDot Bob Camera',
        '{"provider": "mock", "voice": "it_IT-paola-medium"}'::jsonb
    ),
    (
        '50000000-0000-4000-8000-000000000003',
        '33333333-3333-4333-8333-333333333333',
        '50000000-0000-4000-8000-000000000001',
        'FossDot Carol Soggiorno',
        '{"provider": "mock", "voice": "it_IT-paola-medium"}'::jsonb
    ),
    (
        '50000000-0000-4000-8000-000000000004',
        '33333333-3333-4333-8333-333333333333',
        '50000000-0000-4000-8000-000000000002',
        'FossDot Carol Cucina',
        '{"provider": "mock", "voice": "it_IT-paola-medium"}'::jsonb
    ),
    (
        '60000000-0000-4000-8000-000000000001',
        '66666666-6666-4666-8666-666666666666',
        '70000000-0000-4000-8000-000000000001',
        'FossDot Trudy Soggiorno',
        '{"provider": "mock", "voice": "it_IT-paola-medium"}'::jsonb
    ),
    (
        '60000000-0000-4000-8000-000000000002',
        '66666666-6666-4666-8666-666666666666',
        '70000000-0000-4000-8000-000000000002',
        'FossDot Trudy Studio',
        '{"provider": "mock", "voice": "it_IT-paola-medium"}'::jsonb
    ),
    (
        '60000000-0000-4000-8000-000000000003',
        '66666666-6666-4666-8666-666666666666',
        '80000000-0000-4000-8000-000000000001',
        'FossDot Trudy Terrazza',
        '{"provider": "mock", "voice": "it_IT-paola-medium"}'::jsonb
    ),
    (
        '60000000-0000-4000-8000-000000000004',
        '66666666-6666-4666-8666-666666666666',
        '80000000-0000-4000-8000-000000000002',
        'FossDot Trudy Ospiti',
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
