# PenguinFan Naver Blog Promotion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce a publication-ready Korean Naver Blog article and four coordinated 2.5D promotional images for PenguinFan 1.0.9.

**Architecture:** The article is the source of truth for claims, links, captions, and image placement. Four generated images share one visual system and are stored under `marketing/images`, then referenced by absolute placement notes in the final Markdown.

**Tech Stack:** Markdown, OpenAI image generation, PNG

## Global Constraints

- Target general Korean Mac users.
- Identify PenguinFan as a free MIT-licensed independent open-source project.
- State that v1.0.9 is designed and verified around an M2 Max MacBook Pro.
- Do not claim Apple endorsement or guaranteed compatibility with every Mac.
- State that the installer is ad-hoc signed and not Apple-notarized.
- Include repository and release links for `pmh10401/PenguinFan`.
- Use an Apple-inspired 2.5D visual language without copying Apple trademarks.
- Use the approved PenguinFan icon as the character reference.
- Git operations are excluded unless requested explicitly.

---

### Task 1: Publication-Ready Article

**Files:**
- Create: `marketing/naver-blog-penguinfan-1.0.9.md`

**Interfaces:**
- Produces: Final titles, article body, image captions, links, disclosure, hashtags, and share excerpt.

- [ ] Write three search-friendly title candidates and select one recommended title.
- [ ] Write the complete Korean article using short Naver-friendly paragraphs.
- [ ] Add four exact image placement markers and captions.
- [ ] Add repository and release download links.
- [ ] Add compatibility, hardware-control, System mode, and notarization notices.
- [ ] Add an author-developed disclosure, 20 hashtags, and a short share excerpt.

### Task 2: Coordinated Promotional Images

**Files:**
- Create: `marketing/images/penguinfan-hero.png`
- Create: `marketing/images/penguinfan-features.png`
- Create: `marketing/images/penguinfan-walking-speed.png`
- Create: `marketing/images/penguinfan-open-source.png`

**Interfaces:**
- Consumes: `Assets/PenguinFanIcon.png` as the penguin character reference.
- Produces: Four 16:9 PNG images with safe mobile margins.

- [ ] Generate the hero image with a silver MacBook, cool airflow, and `PenguinFan`.
- [ ] Generate the feature overview for curve control, manual RPM, dual fans, and System recovery.
- [ ] Generate the four-stage walking-penguin speed sequence.
- [ ] Generate the free MIT open-source and GitHub download image.
- [ ] Keep colors, lighting, penguin proportions, and typography consistent.

### Task 3: Final Assembly

**Files:**
- Modify: `marketing/naver-blog-penguinfan-1.0.9.md`

**Interfaces:**
- Consumes: The four generated PNG paths.
- Produces: A single ready-to-post article package.

- [ ] Replace image markers with image filenames and finalized captions.
- [ ] Check every product claim against the approved design.
- [ ] Confirm all four local images are referenced once.
- [ ] Present the article and images to the user for posting.
