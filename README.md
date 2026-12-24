<!-- docs-canon:writing multilingual -->
# docs-canon

**Track work on a local, read-only Kanban board. Give instructions in your existing app session.**

[English](#english) · [한국어](#한국어) · [简体中文](#简体中文)　|　[Download v2.1.0](https://github.com/CountJung/docs-canon/releases/download/v2.1.0/docs-canon-2.1.0.zip) · [v2.1.0 notes](docs/HISTORY.md#v210) · [Releases](https://github.com/CountJung/docs-canon/releases) · [MIT](LICENSE)

`Codex` · `Claude Code` · `Gemini CLI` · `Antigravity`　/　`Python 3.11+` · `Git` · `No pip packages`

## English

**The web board is read-only.** Open a card, choose **Copy instructions**, then paste and send the text in the app conversation where the work started. A linked conversation lets you read shared messages. It does not give the board access to the app's input.

| Where | What you can do |
| --- | --- |
| Web board | Search tasks, check progress and evidence, view shared messages and preview a suggested answer. Copying a draft does not submit or approve it. |
| Original app | Choose the conversation, model and files. Send instructions, review changes and run checks there. |
| Terminal | Start a separate batch or request a review explicitly. These commands do not continue the conversation in an open app window. |

The browser cannot send a message, launch an agent, upload files or apply changes. You can still change local preferences and check available usage figures.

Task IDs, acceptance criteria and verification records live in Markdown. Teammates who open the same Git revision see the same recorded work. Each person keeps their own app session.

docs-canon combines an [agent skill](skills/docs-canon/SKILL.md), a Markdown checker and a local board. Viewing the board requires no AI subscription, hosted service or separate database server. For coding and [office work](skills/docs-canon/references/office.md), use your signed-in client within your plan.

### Ask your agent to set it up

Check the publisher, inspect the installer and verify every supplied checksum and signature before running any script.

[Download the v2.1.0 release ZIP](https://github.com/CountJung/docs-canon/releases/download/v2.1.0/docs-canon-2.1.0.zip) and check it against [SHA256SUMS](https://github.com/CountJung/docs-canon/releases/download/v2.1.0/SHA256SUMS). Extract it and give your agent the folder and the project you want to work on. If you cloned this repository, the installer is in [skills/docs-canon](skills/docs-canon/). Upgrading from 1.6.2 or earlier: install Python 3.11 or later first and save any pending drafts. The browser no longer runs agents or applies changes ([details in Korean](docs/HISTORY.md#v200)).

> Inspect the docs-canon installer and check my environment. With my permission, install missing Python and Git, install the skill and verify it. In my project, run docs-canon -init, keep existing documents, open the board and show me the first ready task. Do not send project files to a model during setup.

To install manually, run one command from the extracted **docs-canon** folder.

| Platform | Install and verify | Also install missing prerequisites |
| --- | --- | --- |
| Windows PowerShell | `.\install-global.ps1` | `.\install-global.ps1 -InstallTools` |
| macOS or Linux | `bash ./install-global.sh` | `bash ./install-global.sh --install-tools` |

Choose one command. The optional installation uses a supported package manager and may require permission. AI clients and project SDKs are separate. To add startup instructions for future projects, append `-EnableGlobalRules` or `--with-rules`. This changes user-level agent instructions. The standard installer sets up Claude Code and a shared `.agents` entry for Codex and Gemini CLI. For Antigravity, link or copy the installed skill to the [global skills folder](https://antigravity.google/docs/skills/) at `~/.gemini/config/skills/docs-canon/` after checking for an existing copy.

### Open a project

Start a fresh agent session at the project root. Ask for `docs-canon -init`, use `$docs-canon -init` in Codex or `/docs-canon -init` in a host that offers slash commands. You can also start the board directly from the project root.

```sh
python -I -B -S -X utf8 "$HOME/.claude/skills/docs-canon/scripts/check_docs.py" . --board ensure
```

Use `python3` if needed. Replace `--board ensure` with `--init --dry-run` to preview setup or `--board stop` to stop the server.

- **First visit** · The launcher can create missing starter documents when no task list exists. To inspect the proposed files first, run `--init --dry-run`. Read-only mode applies to the browser.
- **Daily work** · Use **Details and instructions** on a card or subtask. For a decision, choose **Preview** beside a suggested answer. Check the text before copying it into the app.
- **Progress** · Update the task in Markdown. A visible tab refreshes every five seconds. The running indicator reflects a reported start, not a live connection to the worker.
- **Wiki** · Open the **Wiki** tab to search design, troubleshooting and operations notes in `docs/wiki/`. Each page links to its evidence, related pages and tasks. The tab is read-only.

**View app chat** shows exchanges shared with this project. If the list is empty, start in the original app and check the project connection. If an older board still offers **Apply**, preserve any pending draft before switching versions.

### Work across languages

English and Korean menus are available. **Maintain translated documents** saves a preference for the next agent task. The browser flags missing or outdated translations. The agent writes translations separately and keeps the original IDs.

**Sharing** · Keep secrets out of copied instructions. Review file access, permissions and subscription limits in the client or terminal before submitting work.

[Installation and workflow manual in Korean](skills/docs-canon/README.md) · [Checker options](skills/docs-canon/references/check.md) · [Report an issue](https://github.com/CountJung/docs-canon/issues)

## 한국어

**웹 칸반은 읽기 전용입니다.** 카드에서 **지시문 복사**를 누르고, 작업을 시작했던 앱의 대화에 붙여넣어 직접 전송하세요. **앱 대화 보기**는 앱에서 공유한 문답을 보여 줍니다. 대화가 연결돼 있어도 칸반에서 해당 창으로 메시지를 보낼 수 없습니다.

| 작업 위치 | 할 수 있는 일 |
| --- | --- |
| 웹 칸반 | 카드 검색, 진행 상황과 검증 근거 확인, 대화 조회, 제안 답변 미리보기와 지시문 복사. 복사해도 답변이 제출되거나 작업이 승인되지 않습니다. |
| 원래 앱 | 기존 대화에서 모델과 파일을 선택하고 지시를 보냅니다. 변경 검토와 검증도 이 대화에서 이어갑니다. |
| 터미널 | [일괄 작업](skills/docs-canon/README.md#150-일괄-실행)이나 [검토](skills/docs-canon/README.md#자동-검토)를 따로 요청합니다. 열려 있는 앱의 대화로 지시가 전달되지는 않습니다. |

브라우저에서는 에이전트 호출, 파일 첨부, 변경 적용을 할 수 없습니다. 언어·자동 시작 설정과 구독 잔여량 조회는 계속 사용할 수 있습니다.

작업 ID, 완료 조건과 검증 근거는 Markdown에 기록합니다. 팀원은 Git으로 같은 시점의 기록을 공유하고 각자 앱에서 대화를 이어갑니다.

docs-canon은 [에이전트 스킬](skills/docs-canon/SKILL.md), Markdown 검사기와 로컬 칸반을 제공합니다. 보드 조회에는 AI 구독이나 별도 협업 앱, 데이터베이스 서버가 필요 없습니다. 개발과 [사무 업무](skills/docs-canon/references/office.md)는 각자 로그인한 공식 도구에서 구독이 허용하는 범위로 진행합니다.

### 에이전트에게 설치 맡기기

스크립트를 실행하기 전에 [배포처와 설치기, 제공된 체크섬과 서명](skills/docs-canon/SKILL.md#환경-구축과-설치-보안)을 확인하세요.

[2.1.0 릴리스 ZIP](https://github.com/CountJung/docs-canon/releases/download/v2.1.0/docs-canon-2.1.0.zip)을 받아 [SHA256SUMS](https://github.com/CountJung/docs-canon/releases/download/v2.1.0/SHA256SUMS)와 해시를 대조하세요. 압축을 풀고 스킬 폴더와 대상 프로젝트를 에이전트에게 알려 주세요. Git으로 복제했다면 [skills/docs-canon](skills/docs-canon/)에 설치기가 있습니다. 1.6.2 이하에서 올릴 때는 [달라진 점](docs/HISTORY.md#v200)을 먼저 확인하세요.

> docs-canon 설치기와 내 환경을 확인해 줘. Python이나 Git이 없으면 내 동의를 받아 설치하고 스킬까지 설치·검증해 줘. 대상 프로젝트에서 docs-canon -init으로 기존 문서를 보존하면서 칸반을 열고, 지금 시작할 수 있는 첫 작업을 보여 줘. 설치 중에는 프로젝트 파일을 모델에 보내지 마.

직접 설치하려면 압축을 푼 **docs-canon** 폴더에서 환경에 맞는 명령 하나를 실행합니다.

| 환경 | 설치 및 검증 | 누락된 필수 도구까지 설치 |
| --- | --- | --- |
| Windows PowerShell | `.\install-global.ps1` | `.\install-global.ps1 -InstallTools` |
| macOS 또는 Linux | `bash ./install-global.sh` | `bash ./install-global.sh --install-tools` |

누락 도구 설치에는 지원되는 패키지 관리자와 설치 권한이 필요합니다. AI 도구와 프로젝트 SDK는 별도로 준비합니다. 다음 프로젝트부터 에이전트가 작업 시작 시 칸반을 준비하도록 하려면 설치 명령에 `-EnableGlobalRules` 또는 `--with-rules`를 추가합니다. 사용자 전역 에이전트 지침에 시작 규칙이 추가됩니다.

기본 설치기는 Claude Code 원본과 Codex·Gemini CLI용 공용 진입점을 만듭니다. Antigravity에서는 [공식 전역 스킬 경로](https://antigravity.google/docs/skills/)인 `~/.gemini/config/skills/docs-canon/`에 기존 항목이 있는지 확인한 뒤 설치한 스킬 폴더를 연결하거나 복사합니다.

### 프로젝트 열기

프로젝트 루트에서 새 에이전트 세션을 열고 `docs-canon -init`을 요청합니다. Codex에서는 `$docs-canon -init`, 슬래시 명령을 지원하는 환경에서는 `/docs-canon -init`을 사용할 수 있습니다. 터미널에서 직접 열 수도 있습니다.

```sh
python -I -B -S -X utf8 "$HOME/.claude/skills/docs-canon/scripts/check_docs.py" . --board ensure
```

필요하면 `python3`을 사용합니다. 마지막 `--board ensure`를 `--init --dry-run`으로 바꾸면 초기화 내용을 미리 보고, `--board stop`으로 바꾸면 서버를 종료합니다.

- **처음 열기** · 읽기 전용 범위는 브라우저입니다. 실행기는 작업 목록이 없으면 초기 문서를 만들 수 있습니다. 생성할 파일을 먼저 확인하려면 `--init --dry-run`을 사용하세요.
- **지시문 준비** · 카드나 하위 업무에서 **상세 · 지시문 만들기**를 엽니다. 사용자 판단 카드에서는 제안 답변 옆의 **미리보기**로 내용을 확인하세요.
- **진행 확인** · 상태는 작업 목록 원문에서 갱신합니다. 보이는 탭은 5초마다 기록을 다시 읽습니다. [실행 표시](skills/docs-canon/README.md#실행-표시-확인)는 착수 신호를 받은 카드에 붙습니다. 앱이 현재 응답 중인지까지 보장하지는 않습니다.

**앱 대화 보기**가 비어 있으면 원래 앱에서 먼저 대화를 시작하고 [프로젝트 연결](skills/docs-canon/README.md#원본-앱-대화)을 확인하세요. 구버전 화면에 **변경 적용 대기**가 남아 있다면 필요한 변경안을 보관한 뒤 서버를 교체하세요.

### 여러 언어로 협업하기

메뉴는 한국어와 영어를 지원합니다. **선택한 언어의 번역 문서도 관리**를 켜면 다음 작업을 위한 개인 설정이 저장됩니다. 보드는 번역 누락과 갱신 필요 여부를 표시합니다. 에이전트가 원본을 보존하고 같은 작업 ID로 번역 문서를 작성합니다.

**공유 범위** · 복사한 지시문에 비밀값이 없는지 확인하세요. 파일 접근 권한과 구독 한도는 작업을 요청할 앱이나 터미널에서 확인하세요.

[설치 및 사용 설명서](skills/docs-canon/README.md) · [검사기 옵션](skills/docs-canon/references/check.md) · [문제 신고](https://github.com/CountJung/docs-canon/issues)

## 简体中文

**Read-only board** · **View app chat** shows shared messages only. Use **Copy instructions** and send the text in the original app. The browser cannot launch a worker, send files or apply changes.

打开一张任务卡，就能看到**已经实现了什么、哪些测试已通过、哪里受阻、下一步由谁负责**。换用其他智能体或把工作交给同事时，任务 ID、验收标准和验证记录都会保留在仓库里。

docs-canon 将[智能体技能](skills/docs-canon/SKILL.md)、Markdown 检查器和本地网页看板打包在一起。无需另外安装 Orca 等协作应用，也无需数据库或托管看板服务。单独使用看板不需要 AI 订阅。需要 AI 协作时，每个人都可以使用自己已登录的官方客户端，在订阅计划允许的范围内选择智能体。

### 让智能体完成安装

下载[技能包](https://github.com/CountJung/docs-canon/releases/download/v2.1.0/docs-canon-2.1.0.zip)，用 [SHA256SUMS](https://github.com/CountJung/docs-canon/releases/download/v2.1.0/SHA256SUMS) 核对后解压，把技能文件夹和目标项目的位置告诉智能体。如果你克隆了本仓库，安装脚本位于 [skills/docs-canon](skills/docs-canon/)。从 1.6.2 或更早版本升级时，请先安装 Python 3.11 或更高版本，并保存尚未应用的草稿。网页看板不再运行智能体，也不再应用更改。

> 请检查 docs-canon 安装脚本和我的环境。经我同意后安装缺少的 Python 和 Git，然后安装并验证技能。在目标项目中运行 docs-canon -init，保留现有文档，打开看板并告诉我第一个可以开始的任务。安装过程中不要将项目文件发给模型。

也可以在解压后的 **docs-canon** 文件夹中选择一条命令手动安装。

| 环境 | 安装并验证 | 同时安装缺少的依赖 |
| --- | --- | --- |
| Windows PowerShell | `.\install-global.ps1` | `.\install-global.ps1 -InstallTools` |
| macOS 或 Linux | `bash ./install-global.sh` | `bash ./install-global.sh --install-tools` |

安装依赖需要受支持的软件包管理器，系统可能要求授权。AI 客户端和项目 SDK 需另行安装。要让智能体在今后开始项目工作时准备看板，可在安装命令后加上 `-EnableGlobalRules` 或 `--with-rules`。此选项会更新用户级智能体指令。

默认安装程序会为 Claude Code 安装技能，并为 Codex 和 Gemini CLI 创建共享的 `.agents` 入口。使用 Antigravity 时，请先检查[官方全局技能目录](https://antigravity.google/docs/skills/) `~/.gemini/config/skills/docs-canon/` 是否已有内容，再将已安装的技能文件夹链接或复制到该位置。

### 打开项目

在项目根目录启动新的智能体会话，输入 `docs-canon -init`。在 Codex 中可用 `$docs-canon -init`，在支持斜杠命令的客户端中可用 `/docs-canon -init`。也可以在项目根目录直接启动看板。

```sh
python -I -B -S -X utf8 "$HOME/.claude/skills/docs-canon/scripts/check_docs.py" . --board ensure
```

可根据环境使用 `python3`。把 `--board ensure` 换成 `--init --dry-run` 可以预览初始化结果，换成 `--board stop` 可以关闭服务。

- **首次打开** — 看板会查找现有任务清单。如果没有找到，只会补建 `docs/TODO.md`、`docs/STATUS.md` 和 `docs/README.md` 中缺少的文件。智能体会对照实际代码核实候选任务，保留已有文档。
- **Details and instructions** → **Copy instructions** → paste and send in the original app. Terminal batches run separately.
- **交接工作** — 等待外部条件或重新检查已完成的任务时，沿用同一个 ID。检查器可以发现失效链接、缺少的完成证明和依赖问题。将 Markdown 提交到 Git，团队成员就能从同一版本打开自己的看板。

### 多语言协作

看板会根据项目偏好和系统语言选择英文或韩文菜单。选择 **Maintain translated documents** 后，智能体会在下次工作时补充相应语言的文档。一位成员可以用英文菜单阅读中文文档，另一位成员可以阅读韩文文档。任务 ID 将译文与原文关联起来，看板会提示缺失或过期的译文。

**共享范围** — 看板运行在每个人自己的电脑上，团队通过 Git 同步文档。

[韩文安装与使用手册](skills/docs-canon/README.md) · [检查器选项](skills/docs-canon/references/check.md) · [反馈问题](https://github.com/CountJung/docs-canon/issues)

---

[MIT License](LICENSE) © 2026 Sungjin Jung (CountJung) · [Release guide](docs/RELEASING.md) · [Version history](docs/HISTORY.md) · [Wiki](docs/wiki/INDEX.md)
