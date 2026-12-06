# Project structure: QAHives

Generated 2026-12-06 17:45 by `generate_structure.py`. Regenerate with `python generate_structure.py`.

Summary: 128 files, 90 python files (16800 lines), 19 html, 7 css, 2 js.

## Dependencies

`alembic`, `cryptography`, `fastapi`, `httpx`, `jinja2`, `openpyxl`, `pydantic-settings`, `python-docx`, `python-dotenv`, `python-multipart`, `redis`, `reportlab`, `sqlalchemy`, `uvicorn`

## Entry points

| File | Command |
|---|---|
| `app/main.py` | `uvicorn app.main:app --reload` |
| `app/schemas/pointers.py` | `python -m app.schemas.pointers` |
| `app/services/discover.py` | `python -m app.services.discover` |
| `app/services/provision.py` | `python -m app.services.provision` |
| `app/services/runner.py` | `python -m app.services.runner` |
| `app/services/site_config.py` | `python -m app.services.site_config` |
| `app/services/worker.py` | `python -m app.services.worker` |
| `generate_structure.py` | `python -m generate_structure` |

## Directory tree

```text
QAHives/
├── .github/
│   └── workflows/
│       └── deploy.yml  — 45 lines
├── alembic/
│   ├── versions/
│   │   ├── a1f4c9d2b7e0_add_run_remark.py  — functions: has_column, upgrade, downgrade
│   │   ├── c7d2e91f4b3a_add_users.py  — functions: has_table, upgrade, downgrade
│   │   ├── cca1c3ee4092_add_activity_log.py  — functions: has_table, upgrade, downgrade
│   │   ├── d4e8a1b6c3f2_standardize_indexes.py  — standardize indexes and constraints
│   │   └── e5f9b2c7d4a1_add_test_groups.py  — add test_groups table and link test_cases.group_code
│   ├── env.py  — functions: run_migrations_offline, run_migrations_online
│   ├── README
│   └── script.py.mako  — 28 lines
├── app/
│   ├── api/
│   │   └── __init__.py
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py  — classes: Settings; functions: get_settings
│   │   ├── credentials.py  — functions: get_login
│   │   ├── db.py  — classes: Base; functions: compile_bigint_sqlite, build_engine, get_db
│   │   ├── network.py  — functions: trust_proxy, client_ip
│   │   ├── security.py  — functions: load_key, hash_password, verify_password, password_stamp, sign, unsign
│   │   ├── seed.py  — Idempotent seed: syncs test groups and test cases from the suite into the DB.
│   │   └── throttle.py  — classes: FailureThrottle
│   ├── models/
│   │   ├── __init__.py
│   │   ├── activity.py  — classes: Activity
│   │   ├── mixins.py  — Shared building blocks for all models, so every table follows the same conventions.
│   │   ├── project.py  — classes: Project
│   │   ├── project_test.py  — classes: ProjectTest
│   │   ├── run.py  — classes: Run, RunResult
│   │   ├── setting.py  — classes: Setting
│   │   ├── test_case.py  — classes: TestGroup, TestCase
│   │   └── user.py  — classes: User
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── pointers.py  — classes: Case, Snapshot, _SetView, _MapView; functions: is_pointer, group_of, snapshot, cases, case, feature_for +3
│   │   └── site.py  — classes: MailConfig, CaptchaConfig, CaptchaKeys, PaymentConfig, TestUserConfig, LoginEnv +1; functions: config_template
│   ├── services/
│   │   ├── __init__.py
│   │   ├── activity.py  — functions: who, clip, dump, parse_detail, changes, record +7
│   │   ├── auth.py  — classes: Identity; functions: dotenv_data, env_value, now, initials_of, identity, clean +12
│   │   ├── discover.py  — Auto-discover page paths, form selectors, captcha and the shop flow of a site and store them in the DB.
│   │   ├── discover_flow.py  — Walk a site's shop flow and report its route chain: product, cart, checkout, payment.
│   │   ├── doctor.py  — functions: digest, now, slug, ensure_dirs, is_laravel, walk +44
│   │   ├── export.py  — functions: clip, status_hex, summary_pairs, result_cells, group_cells, finding_cells +7
│   │   ├── groups.py  — functions: group_titles, ensure_group
│   │   ├── mailer.py  — classes: MailError; functions: parse_recipients, subject_line, clip, error_summary, codes_label, text_body +5
│   │   ├── pointers.py
│   │   ├── provision.py  — functions: detect_captcha, compute_features, runnable_codes, provision, main
│   │   ├── report.py  — classes: ReportRow, GroupSummary, Finding, Report; functions: stamp, format_seconds, run_duration, actual_result, issue…
│   │   ├── runner.py  — functions: credentials_env, pytest_command, main
│   │   ├── settings.py  — functions: load, grouped, save, common_env, smtp_config
│   │   ├── site_config.py  — classes: SiteInvalidError; functions: format_errors, ensure_register, selected_statement, get_selected, get_pointers, s…
│   │   ├── site_sync.py  — functions: now, mail_ready, live_captcha_forms, unavailable, blocker, user_edit_locks +7
│   │   └── worker.py  — functions: run_dir, kill_tree, request_stop, was_cancelled, forget, read_jsonl +12
│   ├── web/
│   │   ├── static/
│   │   │   ├── css/
│   │   │   │   ├── auth.css  — 536 lines
│   │   │   │   ├── dashboard.css  — 451 lines
│   │   │   │   ├── doctor.css  — 84 lines
│   │   │   │   ├── main.css  — 483 lines
│   │   │   │   ├── run_detail.css  — 363 lines
│   │   │   │   ├── run_live.css  — 466 lines
│   │   │   │   └── ui.css  — 183 lines
│   │   │   └── js/
│   │   │       ├── auth.js  — 163 lines
│   │   │       └── ui.js  — 172 lines
│   │   ├── templates/
│   │   │   ├── _account_menu.html  — standalone page
│   │   │   ├── activity.html  — extends base.html; blocks: title, content
│   │   │   ├── base.html  — standalone page; blocks: title, description, robots, head, content, scripts
│   │   │   ├── dashboard.html  — extends base.html; blocks: title, head, content
│   │   │   ├── doctor.html  — extends base.html; blocks: title, content, scripts
│   │   │   ├── doctor_report.html  — extends base.html; blocks: title, content
│   │   │   ├── email_report.html  — standalone page
│   │   │   ├── login.html  — standalone page; title: Sign in · QAHives
│   │   │   ├── project_form.html  — extends base.html; blocks: title, content
│   │   │   ├── projects.html  — extends base.html; blocks: title, content
│   │   │   ├── run_detail.html  — extends base.html; blocks: title, content
│   │   │   ├── run_live.html  — standalone page
│   │   │   ├── runs.html  — extends base.html; blocks: title, content
│   │   │   ├── settings.html  — extends base.html; blocks: title, content
│   │   │   ├── test_history.html  — extends base.html; blocks: title, content
│   │   │   ├── testcases.html  — extends base.html; blocks: title, content
│   │   │   ├── testcases_form.html  — extends base.html; blocks: title, content
│   │   │   ├── user_form.html  — extends base.html; blocks: title, head, content
│   │   │   └── users.html  — extends base.html; blocks: title, head, content
│   │   ├── __init__.py
│   │   ├── activity.py  — functions: current, require_admin, to_int, activity_page, purge_activity, test_history_page
│   │   ├── auth.py  — classes: AuthMiddleware; functions: safe_next, is_secure, set_session, identity_from_cookie, same_origin, wants_json +7
│   │   ├── doctor.py  — functions: require_enabled, require_admin, go, render, doctor_home, doctor_scan +4
│   │   ├── projects.py  — functions: get_project_or_404, back, visible_config, pointer_states, testcases_groups, validate +8
│   │   ├── routes.py  — functions: ago, duration, host_of, percent, pass_tone, run_row +2
│   │   ├── runs.py  — functions: get_run_or_404, finished_report, notify, wants_json, page_url, result_rows +10
│   │   ├── settings.py  — functions: settings_page, save_settings
│   │   ├── templating.py
│   │   ├── testcases.py  — functions: get_case_or_404, back, validate, validate_new, delete_blocker, render_list +8
│   │   └── users.py  — functions: admin_only, back, render_form, list_users, new_user_form, create_user +4
│   ├── __init__.py
│   └── main.py  — functions: rate_limiter, read_prefix, lifespan, install_prefix, health
├── docs/
├── tests/
│   ├── helpers/
│   │   ├── ai/
│   │   │   ├── ai/
│   │   │   │   └── agent.py  — functions: compact, build_prompt, verified, describe, run_goal
│   │   │   ├── providers/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── anthropic_provider.py  — classes: AnthropicProvider
│   │   │   │   ├── base.py  — classes: ProviderError, Provider
│   │   │   │   ├── factory.py  — functions: create_provider
│   │   │   │   └── openai_provider.py  — classes: OpenAIProvider
│   │   │   ├── __init__.py
│   │   │   ├── actions.py  — functions: target, do_click, do_fill, do_select, do_check, do_press_enter +5
│   │   │   ├── agent.py  — functions: compact, build_prompt, verified, describe, run_goal
│   │   │   ├── config.py  — classes: ProviderSpec, AiSettings; functions: flag, number, text, resolve_provider, load_settings
│   │   │   ├── fallback.py  — functions: report, run, recover_listing, recover_add, recover_checkout, recover_card_form
│   │   │   ├── goals.py  — functions: find_listing, add_to_cart, open_checkout, reach_card_form
│   │   │   ├── models.py  — classes: Goal, Observation, Outcome
│   │   │   ├── observer.py  — functions: ordered_frames, observe
│   │   │   ├── placeholders.py  — functions: available, resolve_key, substitute
│   │   │   └── safety.py  — functions: control_text, violation
│   │   ├── auth.py  — QA user login for flows that need a signed-in user (checkout, cart, account pages).
│   │   ├── captcha.py  — functions: mode, hcaptcha_test_key, recaptcha_test_key, swap_key, rewrite_html, prepare +5
│   │   ├── checkout.py  — functions: card_data, billing_data, classify, read_fields, put_text, set_select +35
│   │   ├── forms.py  — Fill any form with QA test data, based on what each field looks like.
│   │   ├── mailbox.py  — Test emails: unique addresses, reading the QA inbox over IMAP or Mailpit, and checking mail content and templates.
│   │   ├── project.py  — classes: Project
│   │   ├── shop.py  — functions: readable, js, path_of, norm, similar, parse_amount +88
│   │   └── user.py  — classes: TestUser; functions: new_user
│   ├── plugins/
│   │   └── qa_reporter.py  — functions: seconds_of, locator_of, timeout_sentence, expectation_sentence, bare_assert_sentence, trim +9
│   ├── suite/
│   │   ├── auth/
│   │   │   ├── test_login.py  — functions: qa_feedback_watch, env_flag, path_of, unique_email, body_text, message_text +28
│   │   │   └── test_register.py  — functions: qa_feedback_watch, path_of, env_flag, listed, unique_email, saved_selector +38
│   │   ├── checkout/
│   │   │   └── test_checkout.py  — functions: test_checkout_page_opens, test_checkout_summary_matches_cart, test_checkout_empty_required_fields, test_chec…
│   │   ├── contact/
│   │   │   └── test_contact_form.py  — functions: path_of, env_flag, test_mode_enabled, enable_hcaptcha_test_key, body_text, listed +27
│   │   ├── product/
│   │   │   ├── test_cart.py  — functions: test_add_product_to_cart, test_cart_shows_added_item, test_change_quantity, test_remove_product, test_empty_…
│   │   │   └── test_products.py  — functions: test_listing_page_loads, test_product_detail_opens_from_listing, test_price_consistent, test_search_returns_…
│   │   └── groups.json  — 18 lines
│   └── conftest.py  — classes: Credentials; functions: pytest_addoption, pytest_configure, pytest_collection_modifyitems, project, credentials
├── .env.example
├── .gitignore
├── alembic.ini  — 149 lines
├── generate_structure.py  — classes: Project; functions: keep_dir, keep_file, iter_files, read, trim, call_name +5
├── pyproject.toml  — 41 lines
├── README.md  — 101 lines
└── restart.sh
```

## HTTP routes

| Method | Path | Handler | File |
|---|---|---|---|
| GET | `/health` | `health` | `app/main.py` |
| GET | `/activity` | `activity_page` | `app/web/activity.py` |
| POST | `/activity/purge` | `purge_activity` | `app/web/activity.py` |
| GET | `/activity/tests/{case_id}` | `test_history_page` | `app/web/activity.py` |
| GET | `/login` | `login_page` | `app/web/auth.py` |
| POST | `/login` | `login` | `app/web/auth.py` |
| POST | `/logout` | `logout` | `app/web/auth.py` |
| GET | `/doctor` | `doctor_home` | `app/web/doctor.py` |
| POST | `/doctor/apply` | `doctor_apply` | `app/web/doctor.py` |
| POST | `/doctor/preview` | `doctor_preview` | `app/web/doctor.py` |
| GET | `/doctor/reports/{rid}` | `doctor_report` | `app/web/doctor.py` |
| POST | `/doctor/reports/{rid}/rollback` | `doctor_rollback` | `app/web/doctor.py` |
| POST | `/doctor/scan` | `doctor_scan` | `app/web/doctor.py` |
| GET | `/projects` | `list_projects` | `app/web/projects.py` |
| GET | `/projects/new` | `new_project_form` | `app/web/projects.py` |
| POST | `/projects/new` | `create_project` | `app/web/projects.py` |
| POST | `/projects/{project_id}/delete` | `delete_project` | `app/web/projects.py` |
| GET | `/projects/{project_id}/edit` | `edit_project_form` | `app/web/projects.py` |
| POST | `/projects/{project_id}/edit` | `update_project` | `app/web/projects.py` |
| POST | `/projects/{project_id}/toggle` | `toggle_project` | `app/web/projects.py` |
| GET | `/` | `dashboard` | `app/web/routes.py` |
| POST | `/projects/{project_id}/run` | `start_run` | `app/web/runs.py` |
| GET | `/runs` | `list_runs` | `app/web/runs.py` |
| GET | `/runs/{run_id}` | `run_detail` | `app/web/runs.py` |
| POST | `/runs/{run_id}/email` | `email_report` | `app/web/runs.py` |
| GET | `/runs/{run_id}/export/{fmt}` | `export_report` | `app/web/runs.py` |
| GET | `/runs/{run_id}/frame` | `run_frame` | `app/web/runs.py` |
| GET | `/runs/{run_id}/live` | `run_live` | `app/web/runs.py` |
| POST | `/runs/{run_id}/remark` | `save_remark` | `app/web/runs.py` |
| GET | `/runs/{run_id}/state` | `run_state` | `app/web/runs.py` |
| POST | `/runs/{run_id}/stop` | `stop_run` | `app/web/runs.py` |
| GET | `/settings` | `settings_page` | `app/web/settings.py` |
| POST | `/settings` | `save_settings` | `app/web/settings.py` |
| GET | `/testcases` | `list_testcases` | `app/web/testcases.py` |
| GET | `/testcases/new` | `new_case_form` | `app/web/testcases.py` |
| POST | `/testcases/new` | `create_case` | `app/web/testcases.py` |
| POST | `/testcases/{case_id}/delete` | `delete_case` | `app/web/testcases.py` |
| GET | `/testcases/{case_id}/edit` | `edit_case_form` | `app/web/testcases.py` |
| POST | `/testcases/{case_id}/edit` | `update_case` | `app/web/testcases.py` |
| POST | `/testcases/{case_id}/toggle` | `toggle_case` | `app/web/testcases.py` |
| GET | `/users` | `list_users` | `app/web/users.py` |
| GET | `/users/new` | `new_user_form` | `app/web/users.py` |
| POST | `/users/new` | `create_user` | `app/web/users.py` |
| POST | `/users/{user_id}/delete` | `delete_user` | `app/web/users.py` |
| GET | `/users/{user_id}/edit` | `edit_user_form` | `app/web/users.py` |
| POST | `/users/{user_id}/edit` | `update_user` | `app/web/users.py` |
| POST | `/users/{user_id}/toggle` | `toggle_user` | `app/web/users.py` |

## Database models

| Table | Class | File | Columns |
|---|---|---|---|
| `activity_log` | `Activity` | `app/models/activity.py` | id, user_id, actor, action, entity_type, entity_id, project_id, detail, ip, created_at |
| `project_tests` | `ProjectTest` | `app/models/project_test.py` | project_id, test_case_id, applicable, status, last_result, last_run_at, notes |
| `projects` | `Project` | `app/models/project.py` | id, slug, name, stack, env, base_url, config, is_active |
| `run_results` | `RunResult` | `app/models/run.py` | id, run_id, test_case_id, browser, status, duration_ms, error_message |
| `runs` | `Run` | `app/models/run.py` | id, project_id, trigger_type, scope, status, queued_at, started_at, finished_at, summary, log, remark |
| `settings` | `Setting` | `app/models/setting.py` | key, value, updated_at |
| `test_cases` | `TestCase` | `app/models/test_case.py` | id, code, group_code, title, expected, priority, is_active |
| `test_groups` | `TestGroup` | `app/models/test_case.py` | code, title, sort_order, is_active |
| `users` | `User` | `app/models/user.py` | id, username, email, full_name, password_hash, role, is_active, failed_attempts, locked_until, last_login_at |

## Templates

| Template | Notes |
|---|---|
| `app/web/templates/_account_menu.html` | standalone page |
| `app/web/templates/activity.html` | extends base.html; blocks: title, content |
| `app/web/templates/base.html` | standalone page; blocks: title, description, robots, head, content, scripts |
| `app/web/templates/dashboard.html` | extends base.html; blocks: title, head, content |
| `app/web/templates/doctor.html` | extends base.html; blocks: title, content, scripts |
| `app/web/templates/doctor_report.html` | extends base.html; blocks: title, content |
| `app/web/templates/email_report.html` | standalone page |
| `app/web/templates/login.html` | standalone page; title: Sign in · QAHives |
| `app/web/templates/project_form.html` | extends base.html; blocks: title, content |
| `app/web/templates/projects.html` | extends base.html; blocks: title, content |
| `app/web/templates/run_detail.html` | extends base.html; blocks: title, content |
| `app/web/templates/run_live.html` | standalone page |
| `app/web/templates/runs.html` | extends base.html; blocks: title, content |
| `app/web/templates/settings.html` | extends base.html; blocks: title, content |
| `app/web/templates/test_history.html` | extends base.html; blocks: title, content |
| `app/web/templates/testcases.html` | extends base.html; blocks: title, content |
| `app/web/templates/testcases_form.html` | extends base.html; blocks: title, content |
| `app/web/templates/user_form.html` | extends base.html; blocks: title, head, content |
| `app/web/templates/users.html` | extends base.html; blocks: title, head, content |

## Static assets

- `app/web/static/css/auth.css`
- `app/web/static/css/dashboard.css`
- `app/web/static/css/doctor.css`
- `app/web/static/css/main.css`
- `app/web/static/css/run_detail.css`
- `app/web/static/css/run_live.css`
- `app/web/static/css/ui.css`
- `app/web/static/js/auth.js`
- `app/web/static/js/ui.js`

## Tests

| File | Pointer | Test |
|---|---|---|
| `app/services/activity.py` | - | `test_history` |
| `app/web/activity.py` | - | `test_history_page` |
| `tests/suite/auth/test_login.py` | LOG-01 | `test_login_page_loads` |
| `tests/suite/auth/test_login.py` | LOG-02 | `test_login_valid_user` |
| `tests/suite/auth/test_login.py` | LOG-03 | `test_login_wrong_password` |
| `tests/suite/auth/test_login.py` | LOG-04 | `test_login_unknown_email` |
| `tests/suite/auth/test_login.py` | LOG-05 | `test_login_empty_or_invalid_fields` |
| `tests/suite/auth/test_login.py` | LOG-06 | `test_login_captcha_enforced` |
| `tests/suite/auth/test_login.py` | LOG-07 | `test_logout` |
| `tests/suite/auth/test_register.py` | REG-01 | `test_register_page_loads` |
| `tests/suite/auth/test_register.py` | REG-02 | `test_register_empty_required_fields` |
| `tests/suite/auth/test_register.py` | REG-03 | `test_register_invalid_email_format` |
| `tests/suite/auth/test_register.py` | REG-04 | `test_register_weak_or_mismatched_password` |
| `tests/suite/auth/test_register.py` | REG-05 | `test_register_existing_email` |
| `tests/suite/auth/test_register.py` | REG-06 | `test_register_captcha_keys_configured` |
| `tests/suite/auth/test_register.py` | REG-07 | `test_register_missing_captcha` |
| `tests/suite/auth/test_register.py` | REG-08 | `test_register_new_user` |
| `tests/suite/auth/test_register.py` | REG-09 | `test_verification_email_received` |
| `tests/suite/auth/test_register.py` | REG-10 | `test_verify_account_with_email_link` |
| `tests/suite/auth/test_register.py` | REG-11 | `test_login_before_verification` |
| `tests/suite/auth/test_register.py` | REG-12 | `test_reused_or_invalid_verification_link` |
| `tests/suite/checkout/test_checkout.py` | CHK-01 | `test_checkout_page_opens` |
| `tests/suite/checkout/test_checkout.py` | CHK-02 | `test_checkout_summary_matches_cart` |
| `tests/suite/checkout/test_checkout.py` | CHK-03 | `test_checkout_empty_required_fields` |
| `tests/suite/checkout/test_checkout.py` | CHK-04 | `test_checkout_invalid_email` |
| `tests/suite/checkout/test_checkout.py` | CHK-05 | `test_card_form_shown` |
| `tests/suite/checkout/test_checkout.py` | CHK-06 | `test_payment_invalid_card_number` |
| `tests/suite/checkout/test_checkout.py` | CHK-07 | `test_payment_expired_card` |
| `tests/suite/checkout/test_checkout.py` | CHK-08 | `test_payment_empty_card_fields` |
| `tests/suite/checkout/test_checkout.py` | CHK-09 | `test_payment_success` |
| `tests/suite/checkout/test_checkout.py` | CHK-10 | `test_confirmation_content` |
| `tests/suite/checkout/test_checkout.py` | CHK-11 | `test_cart_empty_after_order` |
| `tests/suite/checkout/test_checkout.py` | CHK-12 | `test_confirmation_reload_safe` |
| `tests/suite/contact/test_contact_form.py` | - | `test_mode_enabled` |
| `tests/suite/contact/test_contact_form.py` | CON-01 | `test_contact_page_loads` |
| `tests/suite/contact/test_contact_form.py` | CON-02 | `test_contact_empty_required_fields` |
| `tests/suite/contact/test_contact_form.py` | CON-03 | `test_contact_invalid_email_format` |
| `tests/suite/contact/test_contact_form.py` | CON-04 | `test_contact_captcha_keys_configured` |
| `tests/suite/contact/test_contact_form.py` | CON-05 | `test_contact_missing_captcha` |
| `tests/suite/contact/test_contact_form.py` | CON-06 | `test_contact_valid_submission` |
| `tests/suite/contact/test_contact_form.py` | CON-07 | `test_contact_notification_email` |
| `tests/suite/contact/test_contact_form.py` | CON-08 | `test_contact_acknowledgement_email` |
| `tests/suite/contact/test_contact_form.py` | CON-09 | `test_contact_double_click_submit` |
| `tests/suite/product/test_cart.py` | CRT-01 | `test_add_product_to_cart` |
| `tests/suite/product/test_cart.py` | CRT-02 | `test_cart_shows_added_item` |
| `tests/suite/product/test_cart.py` | CRT-03 | `test_change_quantity` |
| `tests/suite/product/test_cart.py` | CRT-04 | `test_remove_product` |
| `tests/suite/product/test_cart.py` | CRT-05 | `test_empty_cart_state` |
| `tests/suite/product/test_cart.py` | CRT-06 | `test_coupon` |
| `tests/suite/product/test_cart.py` | CRT-07 | `test_add_same_product_twice` |
| `tests/suite/product/test_cart.py` | CRT-08 | `test_add_two_different_products` |
| `tests/suite/product/test_cart.py` | CRT-09 | `test_invalid_quantity` |
| `tests/suite/product/test_cart.py` | CRT-10 | `test_cart_persists` |
| `tests/suite/product/test_cart.py` | CRT-11 | `test_cart_counter_consistent` |
| `tests/suite/product/test_cart.py` | CRT-12 | `test_guest_cart_kept_after_login` |
| `tests/suite/product/test_cart.py` | CRT-13 | `test_rapid_double_click_add` |
| `tests/suite/product/test_products.py` | PRD-01 | `test_listing_page_loads` |
| `tests/suite/product/test_products.py` | PRD-02 | `test_product_detail_opens_from_listing` |
| `tests/suite/product/test_products.py` | PRD-03 | `test_price_consistent` |
| `tests/suite/product/test_products.py` | PRD-04 | `test_search_returns_relevant_products` |
| `tests/suite/product/test_products.py` | PRD-05 | `test_out_of_stock_handling` |
| `tests/suite/product/test_products.py` | PRD-06 | `test_sort_products` |
| `tests/suite/product/test_products.py` | PRD-07 | `test_pagination_or_load_more` |
| `tests/suite/product/test_products.py` | PRD-08 | `test_search_without_match` |
| `tests/suite/product/test_products.py` | PRD-09 | `test_variant_selection` |
| `tests/suite/product/test_products.py` | PRD-10 | `test_invalid_product_url` |

## Environment variables read by the code

| Variable | Used in |
|---|---|
| `DOCTOR_PHP` | `app/services/doctor.py` |
| `DOCTOR_SCAN_ROOTS` | `app/services/doctor.py` |
| `HCAPTCHA_TEST_SITEKEY` | `tests/helpers/captcha.py` |
| `MAILPIT_API_URL` | `tests/helpers/mailbox.py` |
| `PYTHONPATH` | `app/services/worker.py` |
| `QA_ADDRESS` | `tests/helpers/checkout.py` |
| `QA_BROWSER_ARGS` | `app/services/discover.py` |
| `QA_BROWSER_PATH` | `app/services/discover.py` |
| `QA_CAPTCHA_MODE` | `tests/helpers/captcha.py` |
| `QA_CAPTCHA_TIMEOUT` | `tests/helpers/captcha.py`, `tests/suite/contact/test_contact_form.py` |
| `QA_CARD_CVV` | `tests/helpers/checkout.py` |
| `QA_CARD_EXPIRY` | `tests/helpers/checkout.py` |
| `QA_CARD_NUMBER` | `tests/helpers/checkout.py` |
| `QA_CITY` | `tests/helpers/checkout.py` |
| `QA_CONTACT_NOTIFY_TO` | `tests/suite/contact/test_contact_form.py` |
| `QA_COUNTRY` | `tests/helpers/checkout.py` |
| `QA_COUPON_CODE` | `tests/suite/product/test_cart.py` |
| `QA_FIRST_NAME` | `tests/helpers/forms.py`, `tests/suite/auth/test_register.py` |
| `QA_HCAPTCHA_TEST_MODE` | `tests/helpers/captcha.py` |
| `QA_IMAP_HOST` | `tests/helpers/mailbox.py` |
| `QA_IMAP_PASSWORD` | `tests/helpers/mailbox.py` |
| `QA_IMAP_PORT` | `tests/helpers/mailbox.py` |
| `QA_IMAP_USER` | `tests/helpers/mailbox.py` |
| `QA_LAST_NAME` | `tests/helpers/forms.py` |
| `QA_MAILPIT_API_URL` | `tests/helpers/mailbox.py` |
| `QA_MAIL_MODE` | `tests/helpers/mailbox.py` |
| `QA_NEW_ACCOUNT_PASSWORD` | `tests/helpers/checkout.py`, `tests/helpers/mailbox.py` |
| `QA_PHONE` | `tests/helpers/checkout.py` |
| `QA_PROJECT_JSON` | `tests/conftest.py`, `tests/helpers/shop.py` |
| `QA_RUN_DIR` | `tests/plugins/qa_reporter.py` |
| `QA_SECRET_KEY` | `app/core/security.py` |
| `QA_STATE` | `tests/helpers/checkout.py` |
| `QA_TEST_EMAIL` | `tests/helpers/mailbox.py`, `tests/suite/auth/test_register.py` |
| `QA_USER_EMAIL` | `tests/conftest.py`, `tests/helpers/auth.py`, `tests/helpers/checkout.py`, `tests/helpers/shop.py` |
| `QA_USER_PASSWORD` | `tests/conftest.py`, `tests/helpers/auth.py`, `tests/helpers/shop.py` |
| `QA_USER_PASSWORD_FALLBACKS` | `tests/conftest.py` |
| `QA_ZIP` | `tests/helpers/checkout.py` |
| `RECAPTCHA_TEST_SITEKEY` | `tests/helpers/captcha.py` |
| `TRUST_PROXY` | `app/core/network.py` |

## Internal imports

- `alembic/env.py` → `alembic`, `app.core.config`, `app.core.db`, `app.models`
- `alembic/versions/a1f4c9d2b7e0_add_run_remark.py` → `alembic`
- `alembic/versions/c7d2e91f4b3a_add_users.py` → `alembic`
- `alembic/versions/cca1c3ee4092_add_activity_log.py` → `alembic`
- `alembic/versions/d4e8a1b6c3f2_standardize_indexes.py` → `alembic`
- `alembic/versions/e5f9b2c7d4a1_add_test_groups.py` → `alembic`
- `app/core/db.py` → `app.core.config`
- `app/core/seed.py` → `app.models`, `app.schemas.pointers`
- `app/main.py` → `app.core.db`, `app.core.seed`, `app.services.worker`, `app.web`, `app.web.auth`, `app.web.routes`
- `app/models/__init__.py` → `app.models.activity`, `app.models.project`, `app.models.project_test`, `app.models.run`, `app.models.setting`, `app.models.test_case`, `app.models.user`
- `app/models/activity.py` → `app.core.db`, `app.models.mixins`
- `app/models/project.py` → `app.core.db`, `app.models.mixins`
- `app/models/project_test.py` → `app.core.db`
- `app/models/run.py` → `app.core.db`, `app.models.mixins`
- `app/models/setting.py` → `app.core.db`, `app.models.mixins`
- `app/models/test_case.py` → `app.core.db`
- `app/models/user.py` → `app.core.db`, `app.models.mixins`
- `app/schemas/pointers.py` → `app.core.db`, `app.models`, `app.models.test_case`
- `app/schemas/site.py` → `app.schemas.pointers`
- `app/services/activity.py` → `app.core.db`, `app.core.network`, `app.models.activity`, `app.models.project`, `app.models.run`, `app.services`
- `app/services/auth.py` → `app.core.security`, `app.models.user`
- `app/services/discover.py` → `app.core.db`, `app.models.project`, `app.schemas.site`, `app.services.discover_flow`
- `app/services/doctor.py` → `app.services`
- `app/services/export.py` → `app.services.report`
- `app/services/groups.py` → `app.models`
- `app/services/mailer.py` → `app.services`, `app.services.report`, `app.services.settings`
- `app/services/provision.py` → `app.core.db`, `app.core.seed`, `app.models`, `app.schemas.pointers`, `app.schemas.site`, `app.services.discover`, `app.services.site_config`
- `app/services/report.py` → `app.models.project`, `app.models.run`, `app.models.test_case`, `app.services.groups`
- `app/services/runner.py` → `app.core.db`, `app.models`, `app.services`, `app.services.provision`, `app.services.site_config`
- `app/services/settings.py` → `app.models.setting`
- `app/services/site_config.py` → `app.core.db`, `app.models`, `app.schemas.site`
- `app/services/site_sync.py` → `app.core.db`, `app.models`, `app.schemas.pointers`, `app.schemas.site`, `app.services`, `app.services.site_config`
- `app/services/worker.py` → `app.core.db`, `app.models`, `app.services`, `app.services.runner`, `app.services.site_config`
- `app/web/activity.py` → `app.core.db`, `app.models.test_case`, `app.models.user`, `app.services`, `app.web.templating`
- `app/web/auth.py` → `app.core.db`, `app.core.network`, `app.core.security`, `app.core.throttle`, `app.models.user`, `app.services`, `app.web.activity`, `app.web.templating`, `app.web.users`
- `app/web/doctor.py` → `app.services`, `app.web.templating`
- `app/web/projects.py` → `app.core.db`, `app.models`, `app.schemas.site`, `app.services`, `app.services.groups`, `app.services.site_config`, `app.services.site_sync`, `app.services.worker`, `app.web.templating`
- `app/web/routes.py` → `app.core.db`, `app.models`, `app.services`, `app.web.templating`
- `app/web/runs.py` → `app.core.db`, `app.models`, `app.services`, `app.services.report`, `app.services.site_config`, `app.services.worker`, `app.web.templating`
- `app/web/settings.py` → `app.core.db`, `app.services`, `app.web.templating`
- `app/web/testcases.py` → `app.core.db`, `app.models`, `app.schemas.pointers`, `app.services`, `app.services.groups`, `app.web.templating`
- `app/web/users.py` → `app.core.db`, `app.models.user`, `app.services`, `app.web.templating`
- `tests/helpers/ai/actions.py` → `tests.helpers.ai.placeholders`, `tests.helpers.ai.safety`, `tests.helpers.shop`
- `tests/helpers/ai/agent.py` → `tests.helpers.ai.actions`, `tests.helpers.ai.config`, `tests.helpers.ai.models`, `tests.helpers.ai.observer`, `tests.helpers.ai.placeholders`, `tests.helpers.ai.providers.base`, `tests.helpers.ai.providers.factory`, `tests.helpers.shop`
- `tests/helpers/ai/ai/agent.py` → `tests.helpers.ai.actions`, `tests.helpers.ai.config`, `tests.helpers.ai.models`, `tests.helpers.ai.observer`, `tests.helpers.ai.placeholders`, `tests.helpers.ai.providers.base`, `tests.helpers.ai.providers.factory`, `tests.helpers.shop`
- `tests/helpers/ai/fallback.py` → `tests.helpers.ai.agent`, `tests.helpers.ai.config`, `tests.helpers.ai.goals`, `tests.helpers.checkout`, `tests.helpers.shop`
- `tests/helpers/ai/goals.py` → `tests.helpers.ai.models`, `tests.helpers.checkout`, `tests.helpers.shop`
- `tests/helpers/ai/observer.py` → `tests.helpers.ai.models`, `tests.helpers.shop`
- `tests/helpers/ai/placeholders.py` → `tests.helpers.auth`, `tests.helpers.checkout`
- `tests/helpers/ai/providers/anthropic_provider.py` → `tests.helpers.ai.providers.base`
- `tests/helpers/ai/providers/factory.py` → `tests.helpers.ai.config`, `tests.helpers.ai.providers.base`
- `tests/helpers/ai/providers/openai_provider.py` → `tests.helpers.ai.providers.base`
- `tests/helpers/ai/safety.py` → `tests.helpers.ai.models`
- `tests/helpers/checkout.py` → `tests.helpers.ai.fallback`, `tests.helpers.auth`, `tests.helpers.shop`
- `tests/helpers/shop.py` → `tests.helpers.ai.fallback`
- `tests/suite/auth/test_login.py` → `tests.helpers`
- `tests/suite/auth/test_register.py` → `tests.helpers`, `tests.helpers.mailbox`
- `tests/suite/checkout/test_checkout.py` → `tests.helpers.checkout`, `tests.helpers.shop`
- `tests/suite/contact/test_contact_form.py` → `tests.helpers.mailbox`
- `tests/suite/product/test_cart.py` → `tests.helpers.shop`
- `tests/suite/product/test_products.py` → `tests.helpers.shop`
