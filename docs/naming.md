# Naming: spec (Spanish) to code (English)

The spec is written in Spanish; this repo is in English. Criterion ids (H3.1, H4.6) are kept as they are.

## Rule schema `rule.v1`

| Spec | Code |
|---|---|
| `nombre` | `name` |
| `universo` · `red` · `dexes` | `universe` · `network` · `dexes` |
| `volumen_24h_usd_min` | `min_volume_24h_usd` |
| `edad_pool_horas_min` / `_max` | `min_pool_age_hours` / `max_pool_age_hours` |
| `incluir_pools_muertos` | `include_dead_pools` |
| `periodo` · `desde` · `hasta` | `period` · `from` · `to` |
| `entrada` · `logica` · `todas` / `alguna` | `entry` · `logic` · `all` / `any` |
| `condiciones` · `indicador` · `ventana` · `operador` · `valor` | `conditions` · `indicator` · `window` · `operator` · `value` |
| `salida` · `tiempo_max_barras` | `exit` · `max_bars` |
| `tamano` · `nocional_usd` | `sizing` · `notional_usd` |
| `max_posiciones_simultaneas` | `max_open_positions` |
| `max_pct_volumen_barra` | `max_pct_bar_volume` |
| `enfriamiento_barras` | `cooldown_bars` |
| `supuestos` · `campo` · `motivo` | `assumptions` · `field` · `reason` |
| `texto_original` | `original_text` |

## Indicators

| Spec | Code |
|---|---|
| `retorno` | `return` |
| `ratio_volumen` | `volume_ratio` |
| `rango_pct` | `range_pct` |
| `caida_desde_maximo` | `drawdown_from_high` |
| `volatilidad` | `volatility` |
| `volumen_usd_ventana` | `volume_usd_window` |
| `edad_barras` | `age_bars` |
| `cruce_medias` | `ma_cross` |

## Verdicts and labels

| Spec | Code |
|---|---|
| se sostiene | `holds` |
| no se sostiene | `does_not_hold` |
| sin datos suficientes | `insufficient_data` |
| desarrollo / final | `development` / `final` |
| corridas exploratorias / N | `exploration_runs` / `rules_tried` |
| liquidación forzada | `forced_liquidation` |
| backtest común | `naive` mode |
| huella | `commit_hash` |

## Commands

| Spec | Code |
|---|---|
| `make verificar H=N` | `make verify H=N` |
| `make verificar-hasta H=N` | `make verify-through H=N` |
| `docs/verificacion/` | `docs/verification/` |

## API routes

| Spec (16.3) | Here |
|---|---|
| `POST /reglas/validar` | `POST /api/rules/validate` |
| `POST /reglas/explorar` | `POST /api/rules/explore` |
| `POST /reglas/congelar` | `POST /api/rules/freeze` |
| `POST /reglas/veredicto` | `POST /api/rules/verdict` |
| `GET /informes/:id` | `GET /api/reports/:study_id` |
| `GET /verificar/:firma` | `GET /api/verify/:signature` (page: `/verify/:signature`) |
| `GET /datos/estado` | `GET /api/data/status` |
| `/estudios`, `/estudios/:id`, `/estudios/:id/mensajes` | `/api/studies`, `/api/studies/:id`, `/api/studies/:id/messages` |

## MCP tools (spec 17.2)

| Spec | Code |
|---|---|
| `traducir_regla` | `translate_rule` |
| `validar_regla` | `validate_rule` |
| `explorar_regla` | `explore_rule` |
| `congelar_regla` | `freeze_rule` |
| `pedir_veredicto` | `request_verdict` |
| `generar_grafico` | `make_chart` |
| `consultar_analogos` | `query_analogs` |
| `listar_estudios` | `list_studies` |
| `ver_estudio` | `get_study` |
| `python -m mcp.prueba recorrido` / `herramientas` | `python -m mcp_server.check walkthrough` / `tools` (the package is `mcp_server` because `mcp` is the SDK) |
