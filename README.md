<!-- docs-canon:writing multilingual -->
# docs-canon

**One local Kanban board for the people and AI agents working in your repository.**

[English](#english) · [한국어](#한국어) · [简体中文](#简体中文)　|　[1.6.1 source and install checks](docs/HISTORY.md#v161) · [GitHub release v1.6.0](https://github.com/CountJung/docs-canon/releases/download/v1.6.0/docs-canon-1.6.0.zip) · [Releases](https://github.com/CountJung/docs-canon/releases) · [MIT](LICENSE)

`Codex` · `Claude Code` · `Gemini CLI` · `Antigravity`　/　`Python 3.9+` · `Git` · `No pip packages`

## English

**On main** · [Office workflows and skill discovery](skills/docs-canon/references/office.md) cover reconciliation, reporting, legal document comparison, medical record summaries and general administration. Start with installed skills, then review additional guides before linking them to a project. Humanize is on by default for document prose. Use the repository copy for these changes.

**[New in 1.6.0](docs/HISTORY.md#v160)** · Keep conversations with their cards, pass replies between agents in order and choose a writing language independently of the board. The footer refreshes saved quota readings locally every five seconds.

**Batch controls** · Select one card, a range, a target to work through, all ready tasks or a custom instruction. Preview recipients and commands before running. Pause at a step or card, interrupt immediately, or review a checkpoint after restart. Local checks need no AI account. Markdown owns task status. A private SQLite journal stores progress. [Batch controls and CLI](skills/docs-canon/README.md#150-일괄-실행)

Open a card and see **what changed, what was tested, what is blocked and who goes next**. Assign work from the same card. When you switch agents or hand a task to a teammate, the task ID, acceptance criteria and evidence stay in the repository.

docs-canon combines an [agent skill](skills/docs-canon/SKILL.md), a Markdown checker and a local web board. You can run it without a separate collaboration app like Orca, a separate database server or a hosted board. The board works without an AI subscription. For optional AI steps, use the official clients you have already signed into, within the limits of your plan.

### Ask your agent to set it up

Use the [current source](skills/docs-canon/) for 1.6.1. Check the publisher, inspect the installer and verify every supplied checksum and signature before running any script.

[Download the v1.6.0 release ZIP](https://github.com/CountJung/docs-canon/releases/download/v1.6.0/docs-canon-1.6.0.zip), extract it and give your agent the folder and the project you want to work on. If you cloned this repository, the installer is in [skills/docs-canon](skills/docs-canon/).

> Inspect the docs-canon installer and check my environment. With my permission, install missing Python and Git, install the skill and verify it. In my project, run docs-canon -init, keep existing documents, open the board and show me the first ready task. Do not send project files to a model during setup.

Or run the installer yourself from the extracted **docs-canon** folder.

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

- **First visit** — The board looks for an existing task list. If none is found, it creates missing files among `docs/TODO.md`, `docs/STATUS.md` and `docs/README.md`. The agent checks suggested tasks against the implementation. Existing documents are preserved.
- **Daily work** — Pick a card, review the next action and choose **Assign workflow**. In **Settings**, add, remove or reorder steps. Choose each agent, model, installed skill and rework target. A card can override the project default, which can override your personal default.
- **Handoff** — Keep one ID when moving work into a waiting state or reopening it. The checker detects broken links, missing evidence and dependency problems. Commit the shared Markdown so teammates can open their own board from the same revision.

In **AI chat**, use [Ordered relay](skills/docs-canon/README.md#순차-자동-전달) to collect replies from 2–8 steps in your chosen order. The board distinguishes requested models from model IDs returned by the client. Find older completions and long-standing holds below the main lanes.

Choose a model on a card. **Pass message** prepares a board chat draft. **Assign workflow** applies the model to the first step. Leave files blank for local suggestions, check **Preview sharing**, then select **Run instructions**. You can drag windows by their titles and switch between them.

### Try a review loop

| Step | Example assignment | Result |
| --- | --- | --- |
| Plan | Codex with `docs-canon` | Turn the card into acceptance criteria. |
| Implement | Claude Code | Edit a draft of the files you selected. |
| Review | Antigravity with `ponytail-review` if installed | Pass the draft or return specific feedback to the worker. |
| Verify | Codex, optional | Check the revised draft before you approve the diff. |

Use one provider throughout or mix Codex, Claude Code and Antigravity. The default rework limit is two. **Runs** shows feedback and file changes. Only your approval applies the diff. Local syntax checks cover Python and JSON. Run your project's required builds, tests and independent review before marking work done.

### Share a file with one step

Open **Project files**, search by path, select a file and choose **Assign workflow** on the task card. For example, give a worker **Edit**, a reviewer **Read** and everyone else **Do not share**. Paste a screenshot, select its purpose and click the thumbnail to crop or redact. Codex and Claude Code accept PNG and JPEG through the board. Antigravity's headless input accepts text only.

Check **Preview sharing** before starting. All steps receive your task. Restricted findings stay with eligible recipients. Sharing an edit derived from narrower inputs requires a second confirmation. A planner waiting on evidence or a decision stops the run. Collapse a column or the middle of a long checklist or pipeline to keep progress in view.

### Work across languages

The board uses your project preference and system language, with English and Korean menus. Select **Maintain translated documents** to request a language edition from the agent. A teammate can read Chinese documents with English menus while another reads Korean. Shared IDs connect each translation to the original. The board flags missing or outdated translations.

**Sharing boundary.** Each board runs on localhost. Teammates synchronize documents through Git. Each person has a separate local session. Before starting AI work, review the full selected files, instructions and skill text that will go to the selected services. Rework also shares drafts and feedback. Exclude secrets and private data. Sign in yourself and check plan eligibility, remaining usage and extra-credit settings. The board does not switch accounts on a limit.

[Installation and workflow manual in Korean](skills/docs-canon/README.md) · [Checker options](skills/docs-canon/references/check.md) · [Report an issue](https://github.com/CountJung/docs-canon/issues)

## 한국어

**main 브랜치 추가 기능** · [사무 업무와 스킬 탐색](skills/docs-canon/references/office.md)으로 회계·보고·법률·의료 문서와 일반 사무 업무를 진행합니다. 문서 작성 시 Humanize로 문장을 다듬는 설정이 기본으로 켜져 있습니다. 저장소의 최신 소스에서 사용할 수 있습니다.

**[1.6.0 업데이트](docs/HISTORY.md#v160)** · 카드별 대화를 이어가고 에이전트가 순서대로 답변을 전달합니다. 칸반과 새 문서의 언어를 따로 고를 수 있습니다. 하단 잔여량은 5초마다 이 기기에 저장된 값만 확인합니다.

**일괄 실행** · 카드 한 건, 구간, 지정 카드까지, 착수 가능 전체 또는 직접 입력한 작업을 순서대로 실행합니다. 공유 대상과 명령을 검토하고, 응답 후·현재 카드 후·즉시 정지를 선택할 수 있습니다. Markdown에 작업 상태를 유지하고 개인 SQLite 파일에 실행 경과를 보관합니다. [일괄 실행과 명령 사용법](skills/docs-canon/README.md#150-일괄-실행)

카드를 열면 **어디까지 구현했는지, 어떤 시험이 끝났는지, 무엇이 막혔는지, 다음 담당자가 누구인지** 확인하고 바로 작업을 지시할 수 있습니다. 담당자나 에이전트가 바뀌어도 같은 작업 ID로 완료 조건과 검증 근거를 이어갑니다.

docs-canon은 [에이전트 스킬](skills/docs-canon/SKILL.md), Markdown 검사기, 로컬 칸반 웹을 한 패키지로 제공합니다. Orca 같은 별도 협업 앱이나 데이터베이스, 전용 서버를 설치할 필요가 없습니다. 보드만 사용할 때는 AI 구독도 필요 없습니다. AI와 협업할 때는 각자 로그인한 공식 도구와 구독 플랜이 허용하는 범위에서 담당을 선택합니다.

### 에이전트에게 설치 맡기기

1.6.1은 [현재 소스](skills/docs-canon/)에서 받을 수 있습니다. 스크립트를 실행하기 전에 [배포처와 설치기, 제공된 체크섬과 서명](skills/docs-canon/SKILL.md#환경-구축과-설치-보안)을 확인하세요.

[1.6.0 릴리스 ZIP](https://github.com/CountJung/docs-canon/releases/download/v1.6.0/docs-canon-1.6.0.zip)을 풀고 에이전트에게 스킬 폴더와 대상 프로젝트를 알려 주세요. Git으로 복제했다면 [skills/docs-canon](skills/docs-canon/)에 설치기가 있습니다.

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

- **처음 여는 프로젝트** — 기존 작업 목록부터 찾습니다. 없으면 `docs/TODO.md`, `docs/STATUS.md`, `docs/README.md` 중 누락된 파일만 만듭니다. 에이전트가 프로젝트 구현과 문서를 대조해 작업 후보를 확인합니다.
- **작업 지시** — 카드에서 다음 행동을 확인하고 **협업 지시**를 누릅니다. **협업 설정**에서 단계를 추가·삭제·이동하고 담당, 모델, 스킬, 수정 요청을 받을 작업자를 지정합니다. 카드 설정, 프로젝트 설정, 내 기본값 순으로 우선합니다.
- **인수인계** — 보류했다가 다시 시작하거나 완료한 항목을 재점검할 때도 같은 ID를 씁니다. 검사기가 깨진 링크, 완료 근거 누락, 선행 작업 문제를 찾습니다. 팀원이 같은 상태를 보도록 Markdown을 Git으로 공유합니다.

같은 프로젝트에서 앱이 현재 세션을 제공하면 **AI 대화**가 [원본 앱 대화](skills/docs-canon/README.md#원본-앱-대화)로 열립니다. 앱의 답변이 끝난 뒤 칸반에서 이어서 질문할 수 있습니다. 세션 연결과 문답 수신 범위는 앱마다 다릅니다.

**AI 대화**의 [순차 자동 전달](skills/docs-canon/README.md#순차-자동-전달)로 2~8단계의 답변을 지정한 순서로 모읍니다. 요청한 모델과 공식 도구가 알려 준 응답 모델을 구분해 표시합니다. 오래된 완료와 보류 항목은 보드 하단에서 따로 펼쳐 볼 수 있습니다.

카드에서 모델을 고릅니다. **메시지 전달**은 전용 대화 초안을 만들고, **협업 지시**는 첫 단계에 모델을 적용합니다. 파일 선택을 비워 두면 관련 파일을 제안합니다. **공유 범위 확인** 후 **지시 수행**을 누르세요. 제목을 끌어 창을 옮기고 아래 목록에서 창을 전환할 수 있습니다.

### 검토 후 재작업 예시

| 단계 | 담당 예시 | 하는 일 |
| --- | --- | --- |
| 지시자 | Codex + `docs-canon` | 카드의 목표를 검증 가능한 완료 조건으로 정리합니다. |
| 작업자 | Claude Code | 선택한 파일의 작업본을 수정합니다. |
| 리뷰어 | Antigravity + `ponytail-review` 선택 설치 | 검토를 통과시키거나 구체적인 수정 의견을 작업자에게 돌려보냅니다. |
| 최종 검증 | Codex, 선택 단계 | 사용자가 변경을 승인하기 전에 수정 결과를 확인합니다. |

한 서비스로 구성하거나 Codex·Claude Code·Antigravity를 섞을 수 있습니다. 재작업 한도는 기본 2회입니다. **실행 현황**에서 피드백과 파일 차이를 확인하고 승인해야 원본에 반영됩니다. 로컬 구문 검사는 Python과 JSON을 지원합니다. 완료 전에는 프로젝트의 필수 빌드·테스트·독립 리뷰도 진행하세요.

### 단계마다 다른 자료 보내기

**프로젝트 파일**에서 경로를 검색하고 파일을 선택한 뒤 카드에서 **협업 지시**를 여세요. 작업자에게 **수정**, 리뷰어에게 **읽기**를 주고 다른 단계는 **공유 안 함**으로 둘 수 있습니다. 스크린샷을 붙여넣고 용도를 고른 후 썸네일을 눌러 자르거나 민감한 내용을 가리세요. Codex와 Claude Code에는 PNG·JPEG를 첨부할 수 있습니다. Antigravity의 자동 입력은 텍스트만 지원합니다.

**공유 범위 확인**에서 지시문과 단계별 자료를 점검하세요. 공통 지시문은 모든 단계로 전달됩니다. 제한된 자료를 반영한 수정본의 공유에는 별도 동의가 필요합니다. 지시자가 자료나 사용자 판단을 요청하면 다음 단계로 넘어가지 않습니다. 긴 목록에서는 열, 체크리스트 중간 또는 협업 단계를 접어 진행 상황을 확인하세요.

### 여러 언어로 협업하기

프로젝트별 선택과 시스템 언어에 따라 영어 또는 한국어 메뉴를 표시합니다. **문서도 함께 관리**를 선택하면 다음 작업에서 에이전트가 해당 언어의 문서를 추가합니다. 한 팀원은 한국어 문서로, 다른 팀원은 영어 메뉴와 중국어 문서로 같은 ID를 따라갈 수 있습니다. 번역이 누락되거나 오래되면 보드가 알려 줍니다.

**공유 범위** — 보드는 각자의 컴퓨터에서 실행됩니다. 팀의 공통 상태는 Git 문서로 동기화합니다. AI 작업을 시작하기 전에 참여 서비스에 전달될 지시문, 선택한 파일 전체와 스킬 본문을 확인하세요. 재작업에는 작업본과 피드백도 전달됩니다. 비밀값과 사내 비공개 자료는 제외하세요. 각자 로그인하고 구독 자격, 잔여량, 추가 크레딧 설정을 확인하세요. 한도에 도달하면 다른 계정으로 자동 전환하지 않습니다.

[설치 및 사용 설명서](skills/docs-canon/README.md) · [검사기 옵션](skills/docs-canon/references/check.md) · [문제 신고](https://github.com/CountJung/docs-canon/issues)

## 简体中文

打开一张任务卡，就能看到**已经实现了什么、哪些测试已通过、哪里受阻、下一步由谁负责**。你可以直接在卡片中分配任务。换用其他智能体或把工作交给同事时，任务 ID、验收标准和验证记录都会保留在仓库里。

docs-canon 将[智能体技能](skills/docs-canon/SKILL.md)、Markdown 检查器和本地网页看板打包在一起。无需另外安装 Orca 等协作应用，也无需数据库或托管看板服务。单独使用看板不需要 AI 订阅。需要 AI 协作时，每个人都可以使用自己已登录的官方客户端，在订阅计划允许的范围内选择智能体。

### 让智能体完成安装

下载并解压[技能包](https://github.com/CountJung/docs-canon/releases/download/v1.6.0/docs-canon-1.6.0.zip)，把技能文件夹和目标项目的位置告诉智能体。如果你克隆了本仓库，安装脚本位于 [skills/docs-canon](skills/docs-canon/)。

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
- **分配任务** — 在卡片中确认下一步，选择 **Assign workflow**。在 **Settings** 中增删步骤、调整顺序，选择智能体、模型、技能和接收返工意见的负责人。卡片设置优先于项目设置，项目设置优先于个人默认值。
- **交接工作** — 等待外部条件或重新检查已完成的任务时，沿用同一个 ID。检查器可以发现失效链接、缺少的完成证明和依赖问题。将 Markdown 提交到 Git，团队成员就能从同一版本打开自己的看板。

### 试用评审与返工流程

| 步骤 | 分工示例 | 工作内容 |
| --- | --- | --- |
| 规划 | Codex + `docs-canon` | 将目标整理为可核实的验收标准。 |
| 实现 | Claude Code | 在工作副本中修改选定文件。 |
| 评审 | Antigravity，可选配 `ponytail-review` | 通过评审，或将具体修改意见发回实现者。 |
| 最终验证 | Codex，可选 | 在用户批准变更前核对修改结果。 |

可以使用同一个服务完成所有步骤，也可以组合 Codex、Claude Code 和 Antigravity。默认最多返工两次。在 **Runs** 中检查反馈和文件差异，经你批准后才会写入原文件。本地语法检查支持 Python 和 JSON。标记完成前，仍需按项目要求执行构建、测试和独立评审。

### 为每个步骤分配文件

打开 **Project files**，按路径搜索并选择文件，然后在任务卡中选择 **Assign workflow**。例如，给执行者编辑权限，给评审者只读权限，其他步骤保持不共享。粘贴截图，选择用途，点击缩略图裁剪或遮挡敏感内容。Codex 和 Claude Code 支持 PNG 和 JPEG。Antigravity 的无交互输入仅支持文本。

启动前在 **Preview sharing** 中检查每一步的接收范围。所有步骤都会收到任务说明。共享基于受限材料的修改需要额外确认。规划者缺少证据或需要用户决策时，流程会暂停。可以折叠状态列、长清单及工作流的中间步骤。

### 多语言协作

看板会根据项目偏好和系统语言选择英文或韩文菜单。选择 **Maintain translated documents** 后，智能体会在下次工作时补充相应语言的文档。一位成员可以用英文菜单阅读中文文档，另一位成员可以阅读韩文文档。任务 ID 将译文与原文关联起来，看板会提示缺失或过期的译文。

**共享范围** — 看板运行在每个人自己的电脑上，团队通过 Git 同步文档。启动 AI 工作前，请检查将要发送给所选服务的指令、完整文件和技能正文。返工时还会传递工作副本和反馈。请排除密钥及内部资料，自行登录并确认订阅资格、剩余额度和额外付费设置。达到用量上限时，看板不会自动切换账号。

[韩文安装与使用手册](skills/docs-canon/README.md) · [检查器选项](skills/docs-canon/references/check.md) · [反馈问题](https://github.com/CountJung/docs-canon/issues)

---

[MIT License](LICENSE) © 2026 Sungjin Jung (CountJung) · [Release guide](docs/RELEASING.md) · [Version history](docs/HISTORY.md)
