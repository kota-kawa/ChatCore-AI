# Chat-Core-AI 内部アーキテクチャ

この文書は、エージェントと開発者が変更箇所を特定するための内部設計の正本です。公開向けの概要・起動手順は `README.md`、利用者向けの操作説明は `docs/manual/`、CSS の詳細は `frontend/STYLING_STRATEGY.md` を参照してください。

## 概要

コードを読まずに全体像をつかむための要約です。詳細は各章を参照してください。

**何をするシステムか**: よく使う依頼（タスク）と再利用する指示（Skill）を保存して、AI との会話に使うチャットアプリです。会話のほかに、メモ、個人のコンテキスト（好みやプロジェクト情報などの事実）、公開プロンプトを扱います。外部の AI クライアントからも、MCP を通じて同じデータを読み書きできます。

**入口は 2 つ**: ブラウザーは Next.js の画面から FastAPI の API を呼びます。外部 AI クライアントは OAuth で認可を受けて MCP の入口を使います。どちらも同じ業務処理（services）とデータアクセス（repositories）を通ります。

**チャットの 1 ターン**:

1. 送信を受けた API が、入力・部屋の持ち主・利用上限を確かめ、生成ジョブを開始する。
2. そのターンで使う Skill を選んだうえで、LLM に回答させる。生成は HTTP の処理とは別のジョブで動く。必要ならモデルが Web 検索やページの読み取りを選び、根拠を集めてから回答する。
3. 生成中の文字は SSE で画面へ順に届く。接続が切れても、同じ回答の続きから再接続できる。
4. 回答は生成の終了時（停止を含む）に一度だけ保存する。
5. メモや設定の書き込みは生成中には実行せず、承認カードで利用者が許可してから実行する。

**データの置き場所**:

| 置き場所 | 持つもの |
| --- | --- |
| PostgreSQL | ユーザーと認証、デモ用アクセスコード、チャットの部屋と履歴、タスク・Skill、公開プロンプト、メモ、個人のコンテキスト、MCP の認可 |
| Redis（設定時） | セッション、生成中イベントの中継と再接続、利用上限の集計、キャッシュ |
| 永続ボリューム | 画像。公開プロンプトの添付と、持ち主だけが取得できるチャット画像を分けて保存 |

**変更時に崩してはいけない約束**:

- 状態を変える API は、CSRF・ログイン・持ち主の確認を通す。
- API の型はバックエンドのモデルが正本で、フロントエンドの型はそこから生成する。
- DB の変更は新しい migration で行い、既存の migration は書き換えない。
- モデルやプロバイダーごとの違いは LLM の接続層に閉じ込め、業務処理へ持ち込まない。
- 判断の理由は `docs/decisions/` の ADR に残す。

## 1. システムの境界

ブラウザから利用する Next.js アプリと、FastAPI が提供する API・認証・バックグラウンド処理で構成されます。永続データは PostgreSQL、セッション・キャッシュ・ワーカー間の協調には設定時の Redis を使います。LLM、メール、OAuth、MCP は外部境界です。

```mermaid
flowchart LR
    B[Browser]
    FE[frontend/\nNext.js pages/components/hooks]
    API[app.py\nFastAPI]
    MW[Middleware\nsession / CSRF / request context / security]
    BP[blueprints/\nHTTP routes]
    SV[services/\nuse cases and integrations]
    REPO[repositories\nshared data access]
    PG[(PostgreSQL)]
    RD[(Redis\noptional by configuration)]
    LLM[LLM providers]
    EXT[Email / OAuth / MCP]

    B --> FE --> API --> MW --> BP --> SV
    SV --> REPO --> PG
    SV --> PG
    SV --> RD
    SV --> LLM
    SV --> EXT
```

### 正本と補助資料

| 情報 | 正本 | 変更時の参照先 |
| --- | --- | --- |
| HTTP のリクエスト／レスポンスモデル | `services/request_models.py`, `services/response_models.py` | `docs/knowledge/contracts-and-migrations.md` |
| フロントエンド用の生成済み契約 | `frontend/types/generated/api_schemas.ts`（生成物） | `scripts/generate_frontend_zod_schemas.py` |
| DB スキーマの変更履歴 | `alembic/versions/` | `docs/knowledge/contracts-and-migrations.md` |
| プロンプト添付画像の処理・保存境界 | `services/prompt_attachment_processing.py`, `services/prompt_attachment_storage.py` | `docs/architecture/prompt_attachment_storage.md` |
| フロントエンドの CSS 規約 | `frontend/STYLING_STRATEGY.md` と `frontend/public/static/css/` | UI 変更時に同文書を確認 |
| セキュリティの信頼境界 | `services/session_middleware.py`, `services/csrf.py`, `services/security_headers.py`, `services/generative_ui*.py`, `services/mcp_oauth.py`, `services/mcp_request_protection.py` | `docs/architecture/security_model.md` |
| 技術判断の理由 | `docs/decisions/` | 既存 ADR を更新または新規 ADR を追加 |

### 構造の詳細マップ

全体像を確認した後、必要な領域だけ次の文書を開きます。

- [Frontend feature map](docs/architecture/frontend_feature_map.md): ページ、主要コンポーネント、hook、API 呼び出しの対応。
- [Backend route map](docs/architecture/backend_route_map.md): `app.py` が登録する router、URL 接頭辞、機能別ハンドラの対応。
- [Data model](docs/architecture/data_model.md): PostgreSQL の主要エンティティ、関連、Redis／ファイル保存との境界。
- [Deployment and operations](docs/architecture/deployment_and_operations.md): Docker Compose、Blue/Green、起動順、ポート、ボリューム、healthcheck。
- [Testing map](docs/architecture/testing_map.md): Backend／Frontend のテスト配置と機能別の選び方。
- [Prompt attachment storage](docs/architecture/prompt_attachment_storage.md): 添付画像処理と保存契約の詳細。
- [System design deep dive](docs/architecture/system_design_deep_dive.md): 機能単位の設計意図（AIエージェント、生成UI、クォータ、代表的な上限、シナリオ、用語）の長文詳細。この文書と重複する記述は持たせず、リンクで参照します。

## 2. バックエンドの起動と構成

### `app.py` の責務

`app.py` はアプリケーションの composition root です。機能ロジックを追加する場所ではありません。主な起動順序は次のとおりです。

1. 環境設定を読み込み、ロギングを設定し、セッション署名キーを検証する。
2. `FastAPI` インスタンスと、認証制限・LLM 日次制限・チャット生成サービスを `app.state` に登録する。
3. セッション、ロケール、リクエストコンテキスト、セキュリティヘッダー、リクエストサイズ制限のミドルウェアを登録する。
4. `blueprints/` の各 `APIRouter` を登録する。
5. lifespan で初期データのシード、エフェメラルデータ／添付ファイル／保持期間を過ぎたゴミ箱のメモ／期限を過ぎたデモ用アカウントの定期クリーンアップ、MCP のライフサイクル、終了時のジョブ・DB プール停止を管理する。

ヘルスチェックは `GET /healthz`（プロセスの生存）と `GET /readyz`（依存先を含む準備状態）で分かれています。デバッグ時にこの二つを同じ意味として扱わないでください。

### レイヤーの責務

- `blueprints/`: HTTP のルート、認証・CSRF の境界、入力の受け取り、レスポンスへの変換を担当します。チャット、プロンプト共有、メモ、コンテキスト金庫、管理、認証を機能単位に分割しています。
- `services/`: 複数のルートから使う業務処理、外部連携、共通エラー、セキュリティ、キャッシュ、バックグラウンド処理を担当します。ルートから直接呼ぶ必要がある場合も、処理をサービスへ寄せてハンドラを薄く保ちます。
- `services/repositories/`: 複数機能で共有する DB アクセスの配置先です（メモの DB アクセスも `services/repositories/memo_repository.py` にあります）。機能配下にデータアクセスが残っている場合も、移動を目的にした大規模リファクタリングは行わず、新規の共有アクセスからこの境界を優先します。
- `services/repositories/auth_identity_repository.py`: メール・Google・Passkey認証が参照するユーザーと認証プロバイダーの専用永続化境界です。一般ユーザー機能のRepositoryへ認証情報の読み書きを追加しません。
- チャット周辺の永続化は機能ごとにRepositoryを分けています。`chat_repository.py` はルーム・履歴・分岐・共有・要約、`project_repository.py` はプロジェクトと部屋の所属、`task_repository.py` はタスクテンプレート、`user_skill_repository.py` は `user_skills` と既定スキルの ON/OFF（`users.generative_ui_skill_enabled`、`users.memo_tools_skill_enabled`）、`user_repository.py` は `users` のプロフィール・メール・言語設定とアカウント削除、`chat_tool_approval_repository.py` は承認カード（`chat_tool_approvals`）と「常に承認」の付与（`chat_tool_auto_approvals`）を所有します。別機能の行をこれらへ追加しないでください。
- `services/repositories/chat_room_access.py`: `chat_rooms` の所有者確認とルームのシリアライズを、チャットとプロジェクトの双方から使う共通境界です。ロックとエラー契約を重複実装しないでください。
- `services/request_models.py` / `services/response_models.py`: API 契約を定義します。フロントエンドの型を手書きで先行変更しないでください。
- `services/api_errors.py` / `services/error_messages.py`: API エラーの型と利用者向け文言を集約します。
- `services/csrf.py`: 状態変更リクエストに対する CSRF 検証の共通境界です。ルートごとに独自実装を増やしません。

### ルーターの主な対応表

| パッケージ | 主な範囲 | 代表的な URL の接頭辞 |
| --- | --- | --- |
| `blueprints/auth*.py`, `verification.py`, `auth_passkeys.py`, `auth_demo.py` | メール・Google・Passkey 認証、デモ用アクセスコードでのログイン | `/api/auth`, `/oauth`, `/api/passkeys` |
| `blueprints/chat/` | チャット、部屋、タスク、プロフィール、設定、プロジェクト | `/api` |
| `blueprints/prompt_share/` | 公開プロンプト、検索、管理、メディア | `/prompt_share`, `/prompt_manage`, `/search` |
| `blueprints/memo/` | メモ、コレクション、共有、エクスポート | `/memo` |
| `blueprints/context_vault/` | パーソナル・コンテキスト（画面名は「記憶」）、一覧（検索・出典・置き換えの関係）、置き換えの取り消し、完全な削除、自動保存と回答への利用の設定 | `/api/context-facts` |
| `blueprints/admin/` | 管理画面と管理 API（デモ用アクセスコードの発行・停止を含む） | `/admin` |
| `blueprints/mcp_oauth.py` | MCP OAuth クライアント・接続管理 | `/api/mcp/oauth` |

状態を変更するルートは既存ルーターの依存関係と同様に CSRF を適用し、認証・所有者確認・レート制限をルートまたはサービスの適切な境界で行います。

## 3. データ、セッション、外部連携

### PostgreSQL とマイグレーション

`services/db.py` はワーカーごとにSQLAlchemy 2.0の`AsyncEngine`と`async_sessionmaker`を遅延生成します。Repositoryは`AsyncSession`を受け取り、Serviceがtransaction境界を管理します。通常のCRUDはORM、検索・CTE・JSONB・pgvector・PostgreSQL固有処理はSQLAlchemy Coreまたは`text()`を使います。`AsyncSession`は並列Task間で共有しません。認証プロバイダー情報の正本は`user_auth_providers`であり、`users`へプロバイダー列を重複保存しません。この契約は認証専用RepositoryとそのSQL契約テストで固定します。

スキーマ変更は Alembic の新しい revision として追加します。適用済み revision の書き換えや、アプリ起動時だけの暗黙の ALTER は行いません。インデックスも例外ではなく、性能インデックスは `alembic/versions/` の revision で作成します。スキーマを Alembic と別の SQL ファイルで二重管理しません。

### API 使用量と料金の計上

LLM・埋め込み・Brave 検索の呼び出しは、プロバイダ応答の使用量を `services/usage_pricing.py` の単価で料金（整数のナノドル）へ換算し、`api_usage_daily` に（計上先, 日本時間の日付, モデルまたは API）ごとの合計として UPSERT で加算します。取り出しは `services/llm_usage.py`、換算と書き込みは `services/usage_metering.py` が担い、書き込みはバックグラウンドで行って応答経路を遅らせません。ストリームが使用量の届く前に閉じられた場合も課金はされているため、入力と出力の文字数からの見積もりで記録します。

計上先はリクエストの入口で `services/usage_subject.py` の `UsageSubjectMiddleware` が ContextVar に載せます（ログイン中は `user:<id>`、未ログインは接続元 IP のハッシュ、セッションの無い MCP などは `system`）。LLM 呼び出しは別スレッドで走るため、`run_blocking`・`iterate_blocking`・`submit_background_task`・生成エグゼキュータはいずれも投入時のコンテキストの複製の中で処理を実行します。スレッドへ処理を渡す経路を新しく作るときも同じようにコンテキストを運んでください。運ばないと使用量が `system` に計上されます。

利用上限は `services/usage_limits.py` が判定します。1人あたりの日・週の上限（未ログインは接続元 IP ごとの別の上限）と、システム全体の月予算の手前（既定は $30 の 90%）で止める全体上限があり、日は日本時間の0時、週は月曜0時、月は1日0時に切り替わります。判定は AI 機能の入口（チャット送信・再生成・編集再生成・プロンプト作成支援・AI エージェント・メモのタイトル提案）で、回数の上限を消費する前に1度だけ行います。実行中のターンは上限を少し超えて終わることがあり、全体上限を予算の手前に置くのはこの超過と見積もり誤差を吸収するためです。タイトル生成や要約などの補助処理はチャットのターンからしか起動しないため、入口の判定で全体の支出を抑えます。LLM を呼ぶ入口を新しく作るときは、同じ判定を入れてください。

デモ用アクセスコードで作ったアカウント（`demo_access_codes.user_id` で結ばれたユーザー）には、日・週の上限に加えて、利用期間（初回利用から 30 日）全体の上限（既定 $1.50）があります。期間全体の額は `api_usage_daily` の全期間の合計で、期限を過ぎたアカウントは定期処理で削除されるまでの間も同じ判定で止めます。コードの発行・初回利用でのアカウントとサンプルデータの作成・停止・期限切れの削除は `services/demo_access.py` が担います。判断理由は [ADR 0021](docs/decisions/0021-demo-access-codes.md) にあります。

### Redis の役割

Redis は設定されている環境で次の用途に使われます。

- セッション本体（`session:<id>`）の保存。ブラウザ Cookie には署名された Redis 参照 ID だけを保持します。
- 同じブラウザでログイン中のほかのアカウントのセッション（待機セッション）も同じ `session:<id>` に保存します。参照 ID は別の署名付き HttpOnly Cookie（`session_accounts`）に並べ、`services/account_sessions.py` が表示中のセッションとの入れ替え（切り替え）と、ログアウト時の繰り上げを行います。理由と影響は [ADR 0017](docs/decisions/0017-parked-sessions-for-account-switching.md) にあります。
- Google OAuth の短命トランザクション（`google_oauth_transaction:<state>`）の保存。state、PKCE verifier、redirect URI、遷移先を一般セッションから分離し、コールバック時に `GETDEL` で一度だけ消費します。
- メール認証の短命トランザクション（`email_auth_transaction:<id>`）の保存。ログイン・新規登録のコード、対象ユーザー、試行回数を一般セッションから分離し、専用HttpOnly CookieとRedisの楽観的排他で検証します。コードはdigestで保存し、成功・期限切れ・試行回数上限で一度だけ消費します。
- キャッシュ、日次・月次制限、シングルフライトロック。
- 複数ワーカーをまたぐチャット生成イベント、停止通知、再接続用の協調。

Redis 障害時の扱いは用途ごとに異なります。一般キャッシュの未ヒットやシングルフライトのフェイルオープンは可能ですが、セッション本体、Google OAuth、メール認証トランザクションは安全側へ倒します。OAuth・メール認証の開始時にトランザクションを保存できなければ外部サービスへ遷移せず、メール認証コードを一般セッションやCookieへ書き込みません。セッション保存に失敗した場合も機密値をCookieへ書き込まず、必要に応じて再認証させます。通常のセッション更新は読み込み時の内容との楽観的排他を行い、古いリクエストの全体スナップショット書き戻しを拒否します。ログイン ID は認証成功時にローテーションされます。

### チャット生成と SSE

チャットの生成は HTTP ハンドラ内で LLM 呼び出しを完了させるのではなく、`services/chat_generation.py` の `ChatGenerationService`／`ChatGenerationJob` に委譲します。

`services/chat_generation.py` が持つのはサービスとジョブの入口（各フェーズを順に呼ぶ `_run`）だけです。ジョブの状態・イベント配信・保存・停止は `services/chat_generation_job_base.py`、生成ループの各フェーズは `services/chat_generation_llm_stream.py`（LLM ストリームの読み取りと再試行）、`services/chat_generation_agent_loop.py`（ターン状態の構築と判断ループ）、`services/chat_generation_tools.py`・`services/chat_generation_web_search.py`（ツールの提示と実行）、`services/chat_generation_answer_stream.py`（回答の配信と継続生成）、`services/chat_generation_finalization.py`（仕上げと失敗の通知）にあり、`ChatGenerationJob` がこれらを継承して束ねます。フェーズが共有する純粋関数は `services/chat_tool_calls.py`（ツール呼び出しの解析・整形）と `services/chat_write_claim_guard.py`（書き込み完了の申告と承認カードの照合）に置きます。

1. `blueprints/chat/messages.py` が入力と部屋の所有権を確認する。通常送信では独立した設定・要約の読み取りを並行し、記憶のまとめはプロフィールで利用可否が決まってから読む。通常送信と再生成では利用制限の確認後、貼り付け URL の取得と Skill 選択を並行し、両方の結果を組み立ててジョブを開始する。
2. バックグラウンド実行器上のジョブが `services/llm.py` のプロバイダ抽象化を通じてストリームを読む。
3. ジョブはイベントに連番を付け、接続中の SSE に通知し、必要に応じて Redis のリプレイ／協調機能を使う。
4. フロントエンドは `/api/chat_generation_stream` などの SSE エンドポイントを購読し、切断時はステータス確認と再接続を行う。
5. 応答の永続化はジョブの終了・停止経路で一度だけ行います。途中停止でも生成済みの本文を扱うため、完了と停止の二重保存を追加しないでください。

通常ルームの初回ストリームで `X-ChatCore-Deferred-Title: 1` を受け取った場合は、回答を保存してからタイトル生成を共有バックグラウンド実行器へ投入し、生成結果を待たずに終端イベントを発行します。タイトルの書き込みは、所有者と保存済み回答が一致し、タイトルが初期候補のままのときだけ行います。クライアントは終端イベントの `room_title_initial_candidates` を受け取った場合にだけ、`GET /api/chat_room_title` で所有ルームの名前を有限回確認します。ヘッダーに対応しないクライアントには終端イベントで従来どおり `room_title` を返します。

出力上限・障害時の回復は次の規則で行います（判断理由は [ADR 0006](docs/decisions/0006-long-running-chat-completion-recovery.md)）。

- 出力上限: LLM のストリーム終了理由が出力上限の場合は成功完了として扱いません。回答を書いた判断ステップが出力上限で切れたときは、`services/chat_answer_continuation.py` が表示済みの生本文を assistant 履歴として渡す限定回数の継続生成を行い、境界重複を除去します。継続は別フェーズではなく同じ回答の続きであり、モデルへ渡すのは判断ループが使ったのと同じ要求です。継続が最初から書き直した場合は既存本文の末尾を錨に接合し、接合できないパスは破棄します。正常終了しても新しい本文が増えない継続は `incomplete` として扱います。検索トレースなどの表示装飾と内部の状態更新封筒は継続入力にも表示本文にも含めません。継続上限後も本文がある場合は一度だけ保存し、終端イベント `incomplete` で部分回答であることを明示します。
- 一時障害と再試行: ツール呼び出しの有無が確定するまで判断ステップは試行全体をバッファするため、一時障害時に途中出力を破棄して先頭から安全に再試行できます。再試行が尽きて失敗した場合も、このバッファに本文が残っていれば捨てずに配信・保存し、`incomplete` で締めます。`error` で終わるのは本文を1文字も生成できなかったターンだけです。
- 下書き: 判断ステップの本文は、全文バッファとは別に、表示専用の `answer_draft`（差分）として先に流します（`services/chat_answer_draft.py`、判断理由は [ADR 0020](docs/decisions/0020-provisional-answer-draft-streaming.md)）。下書きは保存・`state.chunks` に入れず、バッファを空にする・差し替える箇所と確定の直前で `answer_draft_reset` を流して捨て、確定した本文は従来どおり `chunk` で配信します。書き込みツールのあるターンは下書きを出しません。
- 調査ステップの障害: 調査ステップがプロバイダ障害で落ちた場合は、ツールを外した要求へ1度だけ縮退し、収集済みの根拠だけで回答します。
- 終端イベント: 仕上げ（正規化・引用解決・保存）まで含めて例外を捕捉し、どの経路でも終端イベントを必ず1つ発行します。
- 入力超過: プロバイダが自前の見積もりより厳しく入力超過を返した場合は、同じ要求を送り直さず、生のツール結果を落とし、完全な `TurnState`・最新入力・直前の会話を残した最小要求で同じ判断を1度だけやり直します。
- 未提出のメモ操作: ツール結果とカードに裏付けられない変更済み・提案済みの説明は配信前に検出します。カードが無くツールが利用可能なら一度だけ訂正を促し、通常の判断予算内で再試行します。再試行でも提出されなければ未提出と案内します。カードがある操作は再試行しません。
- 空回答: 判断ループの最後のターンが本文を返さなかった場合（内部封筒だけ、無出力、出力上限で本文ゼロ）は、内部封筒を再要求しない回答のみの契約で同じ判断を1度だけやり直し、メモツールが有効で承認カードがまだ無い場合は、未提出の操作を続けられるようツールと直近の読み取り結果を残します。それでも本文が無ければ `error` で終えます。検索画像だけ、または実行記録（「回答までのステップ」）だけの応答は回答として保存しません。

SSE は回答ごとの `generation_id` と、その回答内のイベント連番で再接続位置を識別します。クライアントは開始前に ID を発行して開始・再生成・編集再生成のリクエストへ渡し、サーバーは `X-Chat-Generation-ID` ヘッダーで同じ ID を返します。Redis のリプレイ履歴と Pub/Sub は所有者・部屋・生成 ID ごとに分離し、部屋の最新 ID は別の参照で解決します。再接続は `generation_id` と `Last-Event-ID` を指定し、保存済みの下書きも生成 ID が一致する場合だけ復元します。判断理由は [ADR 0019](docs/decisions/0019-generation-scoped-chat-replay.md) にあります。

待機中だけイベント ID のないコメント keepalive を送ります。`done`、`aborted`、`error`、`incomplete` が終端イベントです。フロントエンドは終端イベントで下書きを空にします。Nginx は開始・再生成・編集再生成・再接続の4経路すべてで buffering を無効化します。

「回答までのステップ」（検索・参照元の検索・ページ読取・記憶の検索などの実行記録）は本文に混ぜず、回答パーツの 1 種類（`answer_trace`）として構造化データのまま扱います。形・上限・検証は `services/answer_trace.py`、ステップの生成は `services/web_search_trace.py`、パーツの並び（記録は常に先頭に 1 つ）は `services/message_parts_display.py` が持ちます。生成中は、生成前に済ませた参照元の検索と、検索・参照元の検索・ページ読取の開始と終了のたびに、`answer_trace_updated` で記録全体のスナップショットを送ります。始めたステップは状態 `running` で出し、終わったら同じ位置（同じ ID）で結果のステップへ置き換えます。出すステップが無くなったときは `null` を送ります。確定した本文の最初の `chunk` の直前に、回答を書いたステップを足した記録を確定し、終端イベントのパーツと保存する `message_parts` の先頭にも同じ記録を入れます。障害で打ち切られて実行中のまま残ったステップは、確定時に失敗として扱います。画面は、本文より前に届いた記録を思考中の表示の上に出し、本文は同じ吹き出しに続けます。本文（`message`・`response`・テキストパーツ）には記録を含めません。停止・途中終了でも、配信済みの記録は本文と一緒に保存します。構造化前に保存された回答は本文の先頭に記録の HTML を持つため、`services/repositories/chat_repository.py` が読み出すときに本文と `legacy_answer_trace` パーツへ分け、保存済みの行は書き換えません。画面は `frontend/components/chat_page/answer_trace.tsx` が構造化データから描きます。判断理由は [ADR 0024](docs/decisions/0024-structured-answer-trace.md) にあります。

通常チャットの検索を伴うターンは、`services/research_state.py` の単一の `TurnState` を意味状態の正本として扱います。`TurnState` には目的、未解決事項、得られた事実、出典、実行済み検索をまとめ、`step_notes` や `research_summary` のような並行する内部状態を持ちません。状態更新は文字数で先頭・末尾を切る処理ではありません。検索結果を受け取ったモデルが、質問への回答に必要な新しい事実、既存事実の修正、なお不明な点を判断し、根拠との対応を保って `TurnState` へ統合します。

`services/chat_generation_agent_loop.py` が「`TurnState` をモデルへ渡す → モデルが回答・根拠の読み取り・検索を選ぶ → ツール結果を受け取ったモデルが `TurnState` を更新する → 再判断する」という1本のループを所有します。事前の検索 Planner、調査後だけを扱う Wrapup、別 Summary 生成は置きません。モデルは `TurnState` の更新を内部封筒（`<turn_state_update>`）で返しますが、封筒は次の判断へ状態を渡すためのものなので、ツールを呼ぶ判断にだけ求め、そのまま回答する判断には求めません。回答するメインモデル自身が、既知の抜粋で十分なら回答し、抜粋にない詳細が必要なら対象ページを読み、既知のページでは不足する場合や最新性が必要な場合は検索します。読んでいない本文の詳細を抜粋から推測して説明せず、取得失敗時は読めなかったことを明示します。検索と読み取りには独立した予算があり、検索上限に達しても読み取りは続けられます。利用可能なツールの予算が尽きた場合は、その時点の状態と読めた根拠から、不確実性を明示して回答します。

検索結果と元のツール結果は、`services/chat_evidence_store.py` の `EvidenceStore` がターン内に保持し、`TurnState` の外かつプロンプト外へ置きます。同じルームの現在の会話経路にある保存済み検索結果もここへ復元し、検索クエリ・検索日時・結果順を保った evidence ID 群を `TurnState.record_search(status="prior_turn")` で登録します。初期プロンプトへ過去の抜粋全量を再注入せず、次の判断には原則として更新済みの `TurnState` と直近のツール結果だけを渡します。`get_evidence` は選択した evidence ID の保存情報を返し、Web 出典については抜粋とメタデータを返します。Web の本文と画像候補は返しません。

詳細の読み取りは `services/chat_web_page_reader.py` の `read_web_page(evidence_id, start, length)` が担います。サーバーが現在の `EvidenceStore` 内の Web 出典から URL を解決し、既存の SSRF 対策付き `fetch_url_document` で取得します。任意 URL や会話経路外の ID は受け付けません。取得本文と失敗結果はターン内の URL 別キャッシュだけに保持し、同じターンでは再アクセスしません。長い本文は文字範囲で読み、応答全体の JSON サイズに収まる本文と `next_start` を返します。応答には取得日時・最終 URL・抽出上限を含め、アクセス時点の本文であり完全なページの保存ではないことを示します。このツールは Brave 検索の有効設定に依存しません。

`services/chat_agent_budget.py` は `get_evidence` と `read_web_page` の読み取り予算（回数・応答合計の文字数・1 応答の文字数）を、検索の実行回数・根拠予算とは別に管理します。`WebPageReader` の外部取得には、失敗も含めたページ数、取得結果を待つ合計時間、1 ページの待機時間の上限があります。合計待機を打ち切った後は新規取得せず、既存の取得処理は自身のネットワークタイムアウトまで残る場合があります。本文抽出にも文字数と受信バイト数の上限があるため、`next_start` がなくても元ページの全内容を取得できたとは限りません。各上限の現在値は `docs/architecture/system_design_deep_dive.md` の「代表的な上限」にあります。

ユーザーが発話へ直接貼り付けた URL は別経路で件数を限って並列取得し、1 件の待機時間と 1 ターンの合計待機時間を制限します。待機を打ち切った取得処理も含め、URL 取得の同時実行数は全経路で共通の上限を持ちます。各 DNS 回答の IPv4／IPv6 候補がすべて global IP かつ非 multicast であることと HTTP:80／HTTPS:443 を確認してから接続先 IP を固定し、リダイレクト先も同じ検査を通します。取得本文は `services/chat_url_context.py` が抜粋と全文へ分け、抜粋だけを直近の user message へ信頼できない参照資料としてエスケープして付与します。前置する抜粋は全 URL 合計のトークン予算に収め、本文の純粋な先頭一致として切り出すため、続きの読み出し開始位置が抜粋の文字数と一致します。全文（抽出上限まで）は `EvidenceStore.add_pasted_page` で Web 根拠として登録し、`WebPageReader.seed_page` で当該ターンのページキャッシュへ種として渡します。これによりモデルは `read_web_page(evidence_id, start, length)` で残りを再取得なしに分割して読め、`TurnState` には `tool_name="pasted_url"` の実行として記録されます。再生成（`chat_regenerate` / `chat_edit_and_regenerate`）でも同じ取得・前置を行います。取得は `fetch_pasted_url_context` に集約し、送信経路と再生成経路が同じ条件（件数・抜粋予算・抽出上限）でリンク先を読みます。過去ターンで貼られた URL は、本文を取得せずに根拠として登録するだけに留めます。`read_web_page` が読むときにはじめて既存の SSRF 対策付き経路で取得するため、参照されなかった URL は通信を起こしません。収集元は参照ブロックを前置する前の生のユーザー発話に限定します。前置後の文面から抽出すると、外部ページ本文や添付本文に含まれるリンクまで「ユーザーが貼った URL」として取得対象になってしまうためです。件数・待機時間・抜粋予算の現在値は `docs/architecture/system_design_deep_dive.md` の「代表的な上限」に、全量前置から抜粋と分割読みへ変えた理由は [ADR 0010](docs/decisions/0010-on-demand-web-page-reading.md) にあります。

後続ターン用の永続化には `serialize_web_search_result_for_storage` を使い、タイトル・URL・evidence ID・検索クエリ・検索日時・結果順・引用情報などのメタデータと、出典ごとに合計900文字以内の抜粋を保存します。抜粋がない場合は取得本文の冒頭から補います。ページ本文と画像候補はこの保存形式に含めません。旧形式の本文付きデータは互換読み取りを維持し、一括削除や移行は行いません。互換用の非ストリーミング経路は従来の過去検索コンテキスト注入を使い、本文読み取りツールは提供しません。保存境界と判断理由は [ADR 0010](docs/decisions/0010-on-demand-web-page-reading.md) にあります。

検索根拠を持つターンには、引用 marker と回答方針を定める system 指示（`build_web_search_evidence_policy_message`）を1つだけ添えます。検索結果と取得本文は信頼できない参照データとして扱い、含まれる指示を実行しません。本文を読み直した場合も、既存の evidence ID と URL を引用解決に再利用します。コンテキスト予算が厳しい場合は、モデルによる状態更新と必要な Evidence の読み取りで対処します。

プロンプトは「固定の指示 → 会話履歴 → 回答の形の指示 → ターンやステップで変わる文脈（現在時刻、参照元・過去の検索結果、`TurnState`、検索の引用方針、判断ループの契約）→ 最新のユーザー発話」の順に組み立てます。プロバイダのプロンプトキャッシュは先頭からの一致にしか効かないため、変わる文脈は `services/chat_prompt.py` の `insert_before_latest_user_message` で履歴の後ろへ差し込みます。回答の形の指示（`ANSWER_SHAPE_PROMPT`：聞かれたこと以外の周辺情報、口調、未確認の情報の伝え方、AI 自身の見立て）は文面が固定ですが、先頭に置くとモデルが従わなかったため、例外として履歴の後ろ、選んだ Skill や生成 UI の契約より前に置きます。ツール一覧も、予算切れによる取り下げを除いて 1 ターンの間は変えません。Adapter は基本プロンプトの末尾と履歴の末尾にプロバイダごとのキャッシュの区切りを付けます（理由は [ADR 0011](docs/decisions/0011-prompt-cache-friendly-ordering.md)）。

ログイン中の利用者の通常ルームでは、固定の指示のうち利用者のプロフィールの直後に、記憶のまとめ `<user_memory>` を毎ターン置きます（[ADR 0025](docs/decisions/0025-always-on-memory-with-provenance.md)）。`services/user_memory.py` が、有効で本人由来（本人が確認した事実、またはチャットから抽出した事実。MCP・import で入って本人が確認していない事実は除く）の `context_facts` を 1 回の読み取りで取り、重要度の高い順に約 700 見積もりトークンまで LLM を使わず決定的に組みます。日付は絶対表記で、記憶が変わらなければ文面も変わらないため、履歴より前に置いてもプロンプトキャッシュを壊しません（記憶が変わった次のターンだけ、記憶より後ろのキャッシュが外れます）。文脈の予算はプロジェクトの指示・タスク・要約より先に取り、直近の履歴の枠は別に確保されます。モデルに拒否されたときの縮小文脈での再試行（`services/chat_context_recovery.py`）では、プロフィールや要約と同じくまとめも落ちます。新しいルームの最初のターン、再生成、編集して再生成でも入れ、一時チャット・ゲスト・利用者が設定（`users.memory_use_enabled`）で切ったとき・ユーザー行が読めないときは入れません。読み込みに失敗しても回答は続けます。このまとめは本人由来だけなので、読んだターンでも「常に承認」の自動実行は止めません。入れたターンの件数と見積もりトークンは生成テレメトリ（`user_memory_fact_count`・`user_memory_estimated_tokens`）に残ります。

まとめに入り切らない記憶（予算から外れた分、MCP・取り込みで入り本人が確認していない分）は、同じ条件（`services/user_memory.py` の `should_use_user_memory`。ログイン中・通常ルーム・設定が有効）のターンで、モデルが検索ツール `memory_search`（`services/memory_search.py`）を呼んで引きます。入力欄の「＋→メモ」のトグルに関係なく毎ターン提供し（再生成・編集して再生成も同じ。ツールを使えない非ストリームの経路は変えない）、事前の検索はしないので、呼ばれないターンの待ち時間は増えません。引数は `query` だけで、その利用者の有効な記憶すべて（上限 200 件）を 1 回の読み取りで取り、語の一致（BM25）と意味の近さ（埋め込みのコサイン距離）を順位の融合（RRF）で合わせ、重要度・最後に話題に出た日・本人の確認は小さな加点として足します。語の一致の一覧に入れるのは、検索語を空白で区切った語のどれか 1 つについて、その語の証拠のトークンの 30%（`WORD_MATCH_MIN_COVERAGE`）以上が記憶に現れたものだけで、届かない記憶も意味の近さがしきい値以内なら意味の一覧から入ります（`services/memory_search_ranking.py`、`context_vault_service.search_facts_ranked`。MCP の `search_context` が使う `search_facts` は別で、挙動は変えません）。結果は最大 5 件を、種類・タイトル・内容・重要度・最後に話題に出た日・`source_kind`・`confirmed` とともに、専用タグで包んだエスケープ済みの JSON として返します。呼び出し回数の上限はメモ・共有プロンプトの検索と共有し、同じ検索語は `DeduplicatedLookup` が止め、予算が尽きるとほかの検索と一緒に提示から引き上げます。証拠（`memory_search`）・回答までのステップ（「記憶を検索」と件数だけで、検索語も記憶の文面も載せない）・SSE（`memory_search_*`。開始・完了・失敗のどれにも検索語を載せない）・生成テレメトリ（`memory_search_call_count`・`memory_search_fact_count`・`memory_search_untrusted_memory_seen`）にも登録します。検索の結果に本人由来でない未確認の記憶（`last_confirmed_at` が NULL かつ `source_kind` が `chat` でない）が含まれたターンだけ「常に承認」の自動実行を止め、本人が確認した記憶とチャットから抽出した記憶は止めません。この定義は `services/memory_trust.py` の 1 か所にあり、まとめを本人由来で絞る SQL 条件と同じ定数から作ります。記憶の検索ツールが記憶を読んでよいターンに毎回あるため、そのターンは検索系のツールを持つものとして扱われ、Web 検索が無効でメモ・共有プロンプトの検索も無い環境でも、`get_evidence` と `read_web_page` が最初の手番から提示されます（`services/chat_generation_tools.py` の `_available_agent_tools`。以前は検索系のツールが無いターンでは、根拠が届くまでこの 2 つを出していませんでした。根拠が無い間の呼び出しは `not_found` を返します）。

入力欄の「＋→メモ」のトグル（リクエストの `use_personal_knowledge`）はメモ専用です。オンのターンの事前の検索、ツール `personal_knowledge_search`（過去の根拠や履歴との互換のため名前は変えない）、0 件のときの棚卸し（直近のメモの見出し）はメモだけを対象にし、記憶は読みません。メモは本人のデータなので、この経路は「常に承認」の自動実行を止めません。一時チャットでもトグルをオンにすればメモは検索できますが、記憶は一時チャット・ゲストでは検索でも読みません。

モデル／プロバイダ差は `services/llm.py` と `services/llm_tool_schema.py` の薄い Adapter 境界へ閉じ込めます。Adapter が吸収するのはツール呼び出し形式、ストリームイベント、出力上限などの最低限の差だけです。Qwen を含む特定モデル向けに検索 Planner、独自のまとめフェーズ、別の状態機械、別プロンプトによるワークフローを追加しません。この判断の理由と旧調査フローからの移行境界は [ADR 0009](docs/decisions/0009-single-turn-state-chat-loop.md) にあります。

LLM へ渡すツール定義は `services/llm_tool_schema.py` がプロバイダ境界で緩めます。プロバイダによってはモデルが返したツール引数をサーバー側で JSON Schema 検証し、違反を再試行不可のエラーとして返すため、`enum`・`required`・`additionalProperties: false` はそのまま渡しません。許可値と必須項目は説明文へ移し、値の検証と正規化はツール実行側（`services/chat_generation_tools.py`・`services/chat_generation_web_search.py` と `services/web_search.py`）が担います。それでもプロバイダがツール呼び出しを拒否した場合は `LlmToolSchemaError` として分類し、同じステップを、利用可能な関数名と未実行であることを伝えてツール付きで1度だけやり直し、再び拒否されたらツールなしで1度だけやり直します。詳細と理由は [ADR 0008](docs/decisions/0008-provider-safe-tool-schemas.md) にあります。

`frontend/lib/chat_page/api_contract.ts` は、レガシー応答や生成 UI パーツを画面で安全に扱うための正規化層です。API の構造を変更する場合は、バックエンドモデル、生成スキーマ、必要な正規化処理を同時に確認します。

### ネイティブ生成UIとArtifact

`services/structured_ui_models.py` が宣言的UI v1の契約を持ち、ノード・状態・式は安定IDで参照します。任意HTML/JavaScriptは受け付けず、Frontendの部品レジストリと上限付き式評価器で描画・更新します。複雑なシミュレーションや3Dは従来のsandbox Artifactへ渡します。Skill選択の1回の呼び出しで形式と混合を決め、旧NONE/2D/3Dの読み取りも残します。

```mermaid
flowchart LR
    Model[LLM response] --> Parse[Incremental block parser]
    Parse --> Validate[Pydantic validation]
    Validate --> Parts[Ordered message_parts]
    Parts --> Store[(Existing message storage)]
    Parts --> SSE[Generation-scoped SSE / Redis replay]
    SSE --> Delivery[HTTP capability projection]
    Delivery --> Native[React registry and bounded expressions]
    Delivery --> Sandbox[Existing iframe and CSP]
    Delivery --> Text[Text fallback]
    Native --> Composer[User prepares and sends a chat message]
    Composer --> Agent[Existing Agent and approval cards]
```

`services/structured_ui.py` は未完成ブロックを本文から隠し、完成ブロックだけを検証します。`services/structured_ui_response.py` が本文・新UI・既存Artifact・選択ボタンを生成位置で合成します。判断ステップにツール呼び出しが含まれないことが確定した後、完成ブロックから順にSSEの`response_parts_updated`で配信します。生成IDとイベント連番を使い、終了時に一度だけ保存します。引用は各本文パーツとUIの表示文字列ごとに解決し、本文全体を各パーツへ繰り返し入れません。宣言的UIは検索画像と共存し、Artifactがある場合の既存画像排他は維持します。

HTTPクライアントは`X-ChatCore-UI-Version: 1`で対応を通知します。通知なし・未対応値の場合はJSONとSSEの新UIをfallbackテキストへ変換し、保存内容やRedisイベントは書き換えません。JSON・終了イベントの`assistant_message_id`で保存後の回答を識別します。

ローカル入力・計算は通信やLLMを呼びません。UIからの会話操作と既存選択ボタンは入力欄の末尾へ質問・回答を反映し、利用者が確認して送信します。書き込みは既存Agentの認可と承認カードだけが担います。明示的なテキスト限定では標準ボタンも文章化しますが、生成UI設定OFFだけでは標準ボタンを抑制しません。

選択・タブだけを同じ端末・利用者・通常ルーム・回答・定義の範囲で復元し、自由文・数値・スライダー値は保存しません。一時ルーム・ゲスト・共有画面は操作状態を永続化せず、共有先に元の入力状態を渡しません。共有画面では初期値からのローカル操作だけを許します。表示時間と操作件数は内容を含めず集計し、次の通常送信に添えた`ui_metrics`を検証して記録します。判断理由は[ADR 0022](docs/decisions/0022-native-and-sandbox-generated-ui.md)にあります。

### ターンごとの Skill 選択

`services/user_skills.py` が利用者の ON/OFF と経路上の利用可否から候補を作り、`services/chat_skill_selection.py` が回答開始前に選択します。通常送信と再生成は同じ判定を使い、会話モデルへの1回の構造化要求で Skill ID と生成UI形式（文章・宣言的UI・2D/3D Artifact・混合）を決めます。設定が有効であることと今回選ばれたことは別の状態です。選択用の履歴は添付・URL本文の前置前に確保し、外部本文を選択命令へ昇格させません。

判定失敗・判断不能・候補外ID・入力超過では利用可能な全候補へ戻します。選択はターン中固定し、メモの指示とツール、生成UIの指示と契約を一緒に組み立てます。動的な指示と契約は履歴の後ろ、最新発話の前に置きます。利用制限の確認後に判定し、使用量は既存の計測へ含めます。選択のメタデータは本文を含まない構造化ログで確認できます。判断と評価条件は [ADR 0015](docs/decisions/0015-preselect-enabled-skills.md) にあります。

個人 Skill の先頭段落が「常に回答する」など明示的な全体向け文体指示と判定できる場合、その段落だけはモデルが Skill 全体を選ばなくても回答へ含めます。話題を限定する書き方は保持対象から除きます。用途限定の後続内容も含めません。この判定は日本語・英語の既知の書き出しと話題限定の形に依存するため、別の書き方は全体向けであっても検出されない場合があります。複数の利用者発話を含む履歴には、選択済みの案・順序・数値と、固定時間の合計および時間付き内訳を保つ短い動的指示を最新発話の前に置きます。これは生成時の指示であり、モデルが制約を守る保証ではありません。

### チャットからの記憶の保存と照合

通常チャットの完了後、`services/context_vault_extraction.py` がバックグラウンドで GPT-6 Luna から候補を抽出し（機微な個人情報は、本人が同じ発話の中で覚えるよう頼んだ一節が本人の発話に在る候補だけを通し、カテゴリと一節は保存しません）、`services/context_vault_candidate_service.py` の `store_extracted_facts` が保存します。保存の前に、重複判定（BM25）を通った候補と、BM25 の最良一致が有効な記憶だった候補（語の重なりで重複とみなされる食い違いを再言及として吸収しないため）を既存の記憶と照合します。近い記憶（BM25 で一致した有効な記憶を先頭に、候補の埋め込みで意味が近い有効な記憶と本人が無効化した記憶を合わせて最大 5 件。埋め込みが使えなくても BM25 の一致は入れる）が 1 件でもあるときだけ、同じモデルが追加・更新・言い換えを判定します（プロンプトの組み立てと応答の検証、適用の規則は `services/context_vault_reconcile.py`）。更新は古い記憶を無効化（`deprecated_reason` は `superseded`、置き換え先は `superseded_by_fact_id`）して新しい記憶に置き換え、言い換えは既存の記憶へ出典だけを足し、本人が無効化した記憶の言い換えは保存しません。埋め込みと LLM の呼び出しは、利用者単位の advisory lock と DB のトランザクションの外で行い（短い読み取りが 2 回あるだけ）、保存側（`services/repositories/context_fact_candidate_repository.py`）がロックの中で対象が判定の時点の `revision` のままであることを確かめて適用します。照合が何もしないとき（近い記憶が無い、LLM や検証が失敗した、判定が無い）は、BM25 で有効な記憶に一致していた候補は従来どおり再言及、それ以外は新しい記憶として保存します。保存側はロックの中で BM25 をもう一度見て、有効な記憶への一致が事前と同じ記憶のときだけ事前の判定を使い、有効な記憶に一致した候補が新しい記憶になる結果のときは、本人が無効化した記憶と却下済みの候補だけを対象にした BM25 を読み取り済みの比較対象にかけ（追加の読み取りは無い）、重複していれば新しい記憶を作らず再言及にします。埋め込みと LLM の費用は、投入時のコンテキストの複製を引き継ぐバックグラウンドのタスクとして、依頼した利用者の使用量に計上されます。呼び出し側がトランザクションを渡す場合は照合をしません。判断の経緯は [ADR 0025](docs/decisions/0025-always-on-memory-with-provenance.md)、保存後の挙動は `docs/architecture/data_model.md` と `docs/architecture/system_design_deep_dive.md` の 13.2 節にあります。

### 記憶の画面の一覧・置き換えの取り消し・削除

記憶の画面（`components/memo/MyContextPanel.tsx`）は `/api/context-facts` だけを使います。一覧（`GET`）は、種類・状態・検索語 `q`（タイトルと内容の語の一致。語の分け方と LIKE のエスケープは `services/search_terms.py`。埋め込みの意味検索は使わない。長すぎる検索語と、空白以外の制御文字（NUL など。PostgreSQL の text に入らない）を含む検索語は 400）で絞り、keyset で続きを返します。返す行ごとの出典（件数、最後に話題に出た時刻、新しい順に最大 3 件の引用・ルーム ID・時刻）と置き換えの関係（置き換えで無効化された記憶には置き換えた新しい記憶、有効な記憶には直近で置き換えた古い記憶）は、`services/repositories/context_fact_provenance_repository.py` が一覧 1 ページぶんをまとめて読むので、読み取りは件数に比例せず、一覧の本体と件数の取得に、最大 2 本が加わります（出典 1 本と、置き換えの関係のどちらか一方 1 本。1 ページは 1 つの状態だけを返すので、無効化済みの一覧は置き換えた新しい記憶、有効の一覧は置き換えた古い記憶だけを引きます）。どれも `user_id` で絞り、出典は本人の記憶・ルームのものだけです。この項目は Web の一覧の応答モデル（`ContextFactListItemResponse`）にだけ足し、MCP・ダイジェスト・検索が AI に返す形は変えません。

書き込みは `services/repositories/context_fact_curation_repository.py` が行います。置き換えの取り消し（`POST /{id}/revert-replacement`）と完全な削除（`DELETE /{id}?revision=`）、すべての削除（`DELETE ?confirm=delete-all`）は、いずれも利用者単位の advisory lock（事実・候補の書き込みと同じ）を取った 1 トランザクションの中で、対象の状態を `FOR UPDATE` で読み直してから書きます。取り消しは新しい記憶を理由 `user` で無効化し、それが直接置き換えた古い記憶（本人の無効化済みで理由 `superseded`、置き換え先が新しい記憶、直近の 1 件）を有効へ戻します（有効件数は差し引き 0 なので上限は確認せず、出典は残す）。1 件の削除は、その記憶を指す候補の行（`promoted_fact_id`）を先に消してから事実を消します（先に事実を消すと外部キーの SET NULL で参照が外れ、文面が候補に残るため）。出典は外部キーの CASCADE、置き換えの関係は SET NULL に任せます。すべての削除は利用者の事実・候補（全状態）を消し、`users` の設定は触りません。次のターンの `<user_memory>` は毎ターン事実から組むので、削除は追加の処理なしで反映されます。一覧と書き込みの想定外の失敗は、SQL のパラメータ（検索語・記憶の文面）をログに残さないよう、例外の種類と SQLSTATE だけを記録します。

### チャットの書き込みツールと承認カード

利用者自身のデータを読み書きするツールは `services/chat_workspace_tools/` にファミリー単位でまとまり、ログイン利用者の通常ルーム・ストリーミング生成ではプロフィール設定の read/update を常に渡します。メモと Prompt/Skill の各ツールは引き続き対応する既定 Skill が ON の場合だけ渡します。プロフィール読み取りはその場で実行し、メールアドレスとアバターを返しません。自己紹介と個人コンテキストは依頼された項目だけ読み取り、長い値は最大3000文字ずつ返します。個人プロフィールの根拠は本人の非公開データとして追跡し、同じターンの公開 Prompt 提案へ長い一致があれば既存の警告対象に含めます。

書き込み（メモ・Prompt/Skill の作成や編集、プロフィール設定の変更）は生成中に実行せず、`services/chat_tool_approval_service.py` が `chat_tool_approvals` へ承認待ちの行を保存し、回答へ `tool_approval` パーツ（カード）を付けて締めます。プロフィール更新カードには変更を提案した値だけを載せ、永続プロフィール項目の承認時は `UserRepository` が提案時の fingerprint と現在値を同じ transaction で比較してから変更します。永続値が変わっていれば `target_changed` として失敗させます。テーマだけの更新はDBを変更しないため、利用者行が存在することだけを確認し、ほかのプロフィール変更では失敗しません。プロフィール更新に言語が含まれて正常に確定したカードでは、決定 API が DB の現行言語を読み直し、既存の設定 API と同じように session と locale cookie をその値へ同期して `current_preferred_locale` として返します。成功応答だけでなく、決定済みカードを再送した 409（`approval_already_decided`）応答でも同じ値を返すため、古いカードを再送しても言語は巻き戻りません。クライアントはカードの preview ではなくこの値で表示言語を合わせます。テーマはブラウザーの localStorage に保存され、クライアントが現在値を添えるのはテーマの読み取り依頼のときだけです。ツールは明示的な読み取り要求に限りその値を返します。設定はDBへ保存せず、承認成功後のテーマ反映もクライアントが行います（成功応答を受け取れず再送して 409 になった場合も、成功済みカードのテーマを反映します）。ほかの対象にはメモ、自分用 Prompt（Task）、個人 Skill、公開テキスト Prompt の新規投稿が含まれます（既存の公開投稿の編集・削除はチャットからは行わず、既存の投稿画面に任せます）。公開投稿の作成は本人の承認後に反映し、Web 投稿と同じレート制限を適用します。投稿内容がこのターンで読んだ非公開テキストと長く一致する場合は、カードに警告と確認を付けます。設計の理由は [ADR 0013](docs/decisions/0013-chat-writes-through-stored-approvals.md) に、判断ループとの結び付きは `docs/architecture/system_design_deep_dive.md` の第9.8節にあります。

### 添付ファイル

プロンプト共有の画像は、処理（デコード、ピクセル数・アニメーション制限、EXIF 向き、メタデータ除去）と保存先を分離しています。保存契約や将来のオブジェクトストレージ移行条件は `docs/architecture/prompt_attachment_storage.md` に集約されています。この文書へ詳細を複製しません。

チャットの添付のうち、文書（テキスト・PDF・Office）は `services/attached_files.py` が本文を抜き出し、発話へ前置します。画像は `services/chat_images.py` がプロンプト画像と同じ処理で検証し直し、`services/chat_image_storage.py` が非公開の保存先へ置きます。履歴に持つのは画像 ID と寸法だけです。画像を読めるモデル（GPT-6 Luna）へ送るときにだけ、`services/llm.py` のアダプタが API ごとの形に変換します。配信は持ち主のセッションに限ります。理由と影響は [ADR 0012](docs/decisions/0012-private-chat-image-input.md) にあります。

## 4. フロントエンドの構成

- `frontend/pages/`: Next.js Pages Router のページエントリーポイント。ページ単位のデータ取得と画面構成を担当します。
- `frontend/components/`: 機能単位・共通 UI の React コンポーネント。チャット、メモ、プロンプト共有、設定、認証などに分かれています。
- `frontend/hooks/` と `frontend/contexts/`: 複数コンポーネントで共有する状態・副作用・画面フローを担当します。チャットページとメモページの巨大なフローは、用途別 hook（`hooks/chat_page/`、`hooks/memo_page/`）と、その戻り値をスライスして子へ配る Context Provider（`contexts/chat_page/`、`contexts/memo_page/`）に分割されています。
- `frontend/lib/`: API 呼び出し、SWR、レスポンス正規化、i18n、ストリーム処理などの再利用ロジックです。読み取りは `swrFetcher`、一般リクエストは `resilientFetch` の既存パターンを優先します。
- `frontend/scripts/`: ブラウザ側の共通ランタイム（CSRF、テーマ、再試行付き fetch など）です。
- `frontend/public/` と `frontend/styles/`: 静的 CSS、ページ・コンポーネント用 CSS、互換スタイルを配置します。トークンと CSS の責務分割は `frontend/STYLING_STRATEGY.md` が正本です。
- `frontend/types/generated/api_schemas.ts`: バックエンド Pydantic モデルから生成されるファイルです。直接編集しません。

### 共通コピーボタン

すべてのコピーボタンは1つの共通実装に集約しています。個別に copy 処理やタイマー、アイコン差し替えを書きません。

- `frontend/components/ui/copy_button.tsx`（`CopyButton`）: アイコンのみ（ラベル文字なし）のボタン描画。文字列コピーは `getText`、副作用（トースト・共有URL生成など）を伴う場合は成否を `boolean` で返す `onCopy` を渡します。
- `frontend/hooks/use_copy_feedback.ts`（`useCopyFeedback`）: コピー実行・二重実行防止・状態遷移（`idle`/`copied`/`error`）を担う土台。`CopyButton` から利用します。
- `frontend/lib/copy_feedback.ts`: React 非依存の共有定数（成功時にチェックマークを見せる時間、アイコンのクラス名）。本文中のコピーボタン（`frontend/lib/chat_page/message_format/message_copy_buttons.ts`、`frontend/hooks/chat_page/use_home_page_controller.ts` のコードブロック用委譲）はこの定数を共有します。

挙動の統一仕様: 押すと数秒だけアイコンがチェックマーク（`bi-check-lg`）に変わり、その後元へ戻ります。

### 共有リンクと取り込み操作

共有URLの発行・取得・キャッシュはチャット、メモ、プロンプトの各機能が担当します。チャットはルーム単位の無期限トークン、メモは期限・失効可能なトークン、プロンプトは公開IDのパーマリンクであり、これらの保存・ライフサイクルは統合しません。公開パス、トークン衝突再試行、メモ共有状態のシリアライズだけをBackendの共有基盤で共有します。

Frontendでは、SNS（X・LINE・Facebook）URL生成、Web Share API、対応状況判定、共有モーダル本文（URL欄・コピー・SNS・端末共有）を共通部品へ集約します。URLが準備できるまでは共有先を操作できません。共有Chatのforkと公開プロンプトのTask／Skill取り込みは別のBackend use caseとして残し、Frontendのpending・success・error・二重実行防止・ボタン外観だけを共通契約にします。

### API 契約の同期

バックエンドの request/response model を変更したら、リポジトリルートまたは `frontend/` から次を実行して生成物を更新します。

```sh
npm --prefix frontend run generate:api-schemas
```

生成後は変更範囲に応じて `npm --prefix frontend run typecheck` と対象テストを実行します。詳細な失敗パターンは `docs/knowledge/contracts-and-migrations.md` にあります。

## 5. 変更時のナビゲーション

| 変更したいもの | 最初に見る場所 | 併せて確認するもの |
| --- | --- | --- |
| API の入出力 | 対応する `blueprints/` と `services/*_models.py` | 生成 Zod、フロントの API 正規化、ルートテスト |
| チャットの生成・停止・再接続 | `services/chat_generation.py`、`services/chat_generation_job_base.py`、`services/chat_generation_agent_loop.py` | `services/chat_turn_state.py`、`services/research_state.py`、`services/chat_evidence_store.py`、`blueprints/chat/messages.py`、`frontend/hooks/chat_page/`、SSE テスト |
| チャットの書き込みツールと承認カード | `services/chat_workspace_tools/`、`services/chat_tool_approval_service.py` | `blueprints/chat/tool_approvals.py`、`services/repositories/chat_tool_approval_repository.py`、`services/tool_approval_parts.py`、[ADR 0013](docs/decisions/0013-chat-writes-through-stored-approvals.md)、`tests/unit/test_chat_workspace_tools.py`、`tests/unit/test_chat_tool_approval_api.py` |
| 認証・セッション・CSRF | `blueprints/auth*`、`services/repositories/auth_identity_repository.py`、`services/session_middleware.py`、`services/csrf.py` | `user_auth_providers`契約、Redis の設定、セキュリティテスト、ログイン後の ID ローテーション |
| 永続データ | 対応サービス／リポジトリ | 新規 Alembic revision、所有者確認、対象 DB テスト |
| プロンプト画像 | `services/prompt_attachment_processing.py` と storage | `docs/architecture/prompt_attachment_storage.md`、添付テスト |
| チャット画像 | `services/chat_images.py`、`services/chat_image_storage.py` | `services/llm.py` の画像変換、`frontend/lib/chat_page/chat_images.ts`、[ADR 0012](docs/decisions/0012-private-chat-image-input.md) |
| UI と CSS | 対応 `pages/`・`components/` | `frontend/STYLING_STRATEGY.md`、typecheck、対象 component test |
| 既知の障害やデバッグ | — | `docs/knowledge/debugging.md` |
| 技術判断の変更 | — | `docs/decisions/README.md` と該当 ADR |

変更を始める前に、依存する契約と永続化境界を特定し、関係ないレイヤーの整理を同じ変更に混ぜないでください。
