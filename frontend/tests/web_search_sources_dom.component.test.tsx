// Web検索の出典と検索経過のDOM表示を検証する。
// Tests web search sources dom behavior.

import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import {
  bindAnswerTraceResize,
  bindWebSearchSourcesInteractions,
} from "../lib/chat_page/web_search_sources_dom";

// jsdom は prefers-reduced-motion を持たないため、アニメーション経路を必ず通す。
// jsdom has no prefers-reduced-motion, so force the animated path.
vi.mock("../lib/chat_page/dom", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../lib/chat_page/dom")>()),
  prefersReducedMotion: () => false,
}));

// 仮想リストの行は内容なりの高さで測られる。開閉アニメーションが終了値を
// 適用したまま残ると、外側パネルの高さが開いた瞬間の値で固定され、あとから
// ステップの「参照したWebサイト」を開いても伸びず、あふれた内容が下の
// メッセージへ重なる。ここではその固定が必ず解除されることを守る。
// Virtual-list rows are measured from their content. If the open/close animation
// keeps applying its end value, the outer panel stays frozen at the height it had
// when it opened, so a step expanded later overflows onto the messages below.
// These tests pin down that the pinned height is always released.

const TRACE_HTML = [
  '<details class="web-search-sources web-search-sources--trace">',
  '<summary class="web-search-sources__summary">回答までのステップ</summary>',
  '<div class="web-search-sources__list">',
  '<ol class="web-search-sources__steps">',
  '<li class="web-search-sources__step web-search-sources__step--has-sources">',
  '<details class="web-search-sources__step-details">',
  '<summary class="web-search-sources__step-summary">Web検索</summary>',
  '<div class="web-search-sources__step-body">出典</div>',
  "</details></li></ol></div></details>",
].join("");

type FakeAnimation = {
  cancel: ReturnType<typeof vi.fn>;
  finish: () => void;
  onfinish: (() => void) | null;
  oncancel: (() => void) | null;
  keyframes: Keyframe[];
  options: KeyframeAnimationOptions;
};

const animations: FakeAnimation[] = [];
let cleanup: (() => void) | null = null;

function mountTrace(panelHeight = 240) {
  const container = document.createElement("div");
  container.className = "bot-message";
  container.innerHTML = TRACE_HTML;
  document.body.appendChild(container);
  // jsdom はレイアウトしないので、アニメーションが必要と判断できる高さを与える。
  // jsdom does not lay out, so give the list a height the animation can act on.
  const list = container.querySelector<HTMLElement>(".web-search-sources__list");
  if (list) {
    Object.defineProperty(list, "scrollHeight", { value: panelHeight, configurable: true });
    // 閉じるときの開始高さは実測（レイアウト）から取るため、こちらも与える。
    // Closing reads its start height from layout, so provide that as well.
    list.getBoundingClientRect = () => ({ height: panelHeight, width: 0 }) as DOMRect;
  }
  cleanup = bindWebSearchSourcesInteractions(container);
  return container;
}

function openTrace(container: HTMLElement) {
  const summary = container.querySelector<HTMLElement>(".web-search-sources__summary");
  if (!summary) throw new Error("the trace was not rendered");
  summary.click();
  return summary;
}

beforeAll(() => {
  if (typeof Element.prototype.scrollIntoView !== "function") {
    Element.prototype.scrollIntoView = () => {};
  }
  // jsdom には Web Animations API が無いため、終了と cancel を観測できる最小の
  // スタブを置く。fill: "both" の「終了後も効き続ける」性質を再現する。
  // jsdom has no Web Animations API, so stub the minimum needed to observe finish
  // and cancel, mirroring how a fill: "both" animation keeps applying its end value.
  Element.prototype.animate = function animate(
    this: Element,
    keyframes: Keyframe[] | PropertyIndexedKeyframes | null,
    options?: number | KeyframeAnimationOptions,
  ) {
    const element = this as HTMLElement;
    const animation: FakeAnimation = {
      cancel: vi.fn(() => {
        element.dataset.animationFill = "released";
      }),
      onfinish: null,
      oncancel: null,
      finish() {
        element.dataset.animationFill = "pinned";
        this.onfinish?.();
      },
      keyframes: (keyframes ?? []) as Keyframe[],
      options: (typeof options === "object" ? options : {}) as KeyframeAnimationOptions,
    };
    animations.push(animation);
    return animation as unknown as Animation;
  } as typeof Element.prototype.animate;

  Element.prototype.getAnimations = function getAnimations(this: Element) {
    const element = this as HTMLElement;
    if (element.dataset.animationFill !== "pinned") return [];
    return animations
      .filter((animation) => animation.cancel.mock.calls.length === 0)
      .map((animation) => animation as unknown as Animation);
  } as typeof Element.prototype.getAnimations;
});

afterEach(() => {
  cleanup?.();
  cleanup = null;
  animations.length = 0;
  document.body.innerHTML = "";
});

// 開閉が「かくつく」原因は、高さに関係なく一定の短い時間で、しかも終端寄りの
// カーブで動かしていたこと。背の高いパネルほど最初の1フレームで大きく跳ね、
// 残りが這うように見えていた。所要時間が距離に追随することを守る。
// The open/close motion stuttered because it ran for a fixed, short duration with a
// back-loaded curve regardless of distance: the taller the panel, the further it
// jumped on the first frame before crawling to the end. Pin down that the duration
// now follows the distance travelled.
describe("web search sources open/close motion", () => {
  it("gives a taller panel a longer expansion so the per-frame movement stays even", () => {
    const shortDuration = (() => {
      openTrace(mountTrace(160));
      return animations[0].options.duration as number;
    })();

    cleanup?.();
    animations.length = 0;
    document.body.innerHTML = "";

    openTrace(mountTrace(600));
    const tallDuration = animations[0].options.duration as number;

    expect(tallDuration).toBeGreaterThan(shortDuration);
    // 60fps での1フレームあたりの平均移動量。修正前は 600px を 170ms 固定で動かして
    // いたため約59pxで、しかもカーブの偏りで初速はその4倍近くあった。
    // Average movement per 60fps frame. Before this fix a 600px panel moved over a
    // fixed 170ms — about 59px per frame, and the curve made the first frames nearly
    // four times that.
    expect((600 / tallDuration) * 16.7).toBeLessThan(32);
  });

  it("caps the expansion so a very tall panel never drags", () => {
    openTrace(mountTrace(20000));
    expect(animations[0].options.duration as number).toBeLessThanOrEqual(440);
  });

  it("closes at least as quickly as it opens", () => {
    const container = mountTrace(600);
    openTrace(container);
    const openDuration = animations[0].options.duration as number;
    animations[0].finish();

    openTrace(container);
    const closeDuration = animations[1].options.duration as number;

    expect(closeDuration).toBeLessThan(openDuration);
  });

  it("animates the height alone so the panel does not slide and grow at once", () => {
    openTrace(mountTrace());

    // transform を重ねると動きが二重になり、フレーム落ちが「かくつき」として目立つ。
    // Stacking a transform on top doubles the motion and makes dropped frames obvious.
    expect(animations[0].keyframes.every((frame) => frame.transform === undefined)).toBe(true);
    expect(animations[0].keyframes.some((frame) => frame.height !== undefined)).toBe(true);
  });
});

describe("web search sources height lock", () => {
  it("releases the animated height once the panel finished opening", () => {
    const container = mountTrace();
    const summary = container.querySelector<HTMLElement>(".web-search-sources__summary");
    const list = container.querySelector<HTMLElement>(".web-search-sources__list");
    if (!summary || !list) throw new Error("the trace was not rendered");

    summary.click();
    expect(animations).toHaveLength(1);

    animations[0].finish();

    // 終了値が残っていると、あとから伸びられずにあふれる。
    // A lingering end value is what stops the panel from growing later.
    expect(animations[0].cancel).toHaveBeenCalled();
    expect(list.style.height).toBe("");
    expect(list.style.overflow).toBe("");
  });

  it("releases a stale height lock when a step is expanded", () => {
    const container = mountTrace();
    const list = container.querySelector<HTMLElement>(".web-search-sources__list");
    const stepDetails = container.querySelector<HTMLDetailsElement>(
      "details.web-search-sources__step-details",
    );
    if (!list || !stepDetails) throw new Error("the trace was not rendered");

    // 高さが固定されたまま残っている状態を作る。
    // Simulate a height that stayed pinned.
    list.dataset.animationFill = "pinned";
    list.style.height = "120px";
    animations.push({
      cancel: vi.fn(() => {
        list.dataset.animationFill = "released";
      }),
      onfinish: null,
      oncancel: null,
      finish() {},
      keyframes: [],
      options: {},
    });

    stepDetails.open = true;
    stepDetails.dispatchEvent(new Event("toggle"));

    expect(animations[0].cancel).toHaveBeenCalled();
    expect(list.style.height).toBe("");
  });
});

describe("answer trace auto-scroll when a new step appears", () => {
  let capturedResizeCallback: ((entries: { contentRect: { height: number } }[]) => void) | null = null;
  let savedResizeObserver: typeof ResizeObserver | undefined;

  beforeEach(() => {
    capturedResizeCallback = null;
    savedResizeObserver = global.ResizeObserver;
    // bindAnswerTraceResize が使う ResizeObserver をスタブに置き換え、コールバックを捕捉する
    // Replace the ResizeObserver used by bindAnswerTraceResize with a stub to capture its callback
    global.ResizeObserver = class {
      constructor(cb: (entries: { contentRect: { height: number } }[]) => void) {
        capturedResizeCallback = cb;
      }
      observe() {}
      unobserve() {}
      disconnect() {}
    } as unknown as typeof ResizeObserver;
  });

  afterEach(() => {
    if (savedResizeObserver !== undefined) {
      global.ResizeObserver = savedResizeObserver;
    } else {
      delete (global as Record<string, unknown>).ResizeObserver;
    }
  });

  function mountTraceInChatMessages({ nearBottom = true, hasThinking = true } = {}) {
    const chatMessages = document.createElement("div");
    chatMessages.className = "chat-messages";

    // jsdom はレイアウトしないのでスクロール計算に使う値を差し込む
    // jsdom does not lay out, so inject the values used in the scroll calculation
    const scrollHeight = 1000;
    const clientHeight = 600;
    // isNearBottom: scrollHeight - scrollTop - clientHeight <= STICKY_SCROLL_BOTTOM_THRESHOLD_PX (72)
    const scrollTopValue = nearBottom ? scrollHeight - clientHeight - 10 : 100;
    const scrollTopSetter = vi.fn();
    Object.defineProperty(chatMessages, "scrollHeight", { value: scrollHeight, configurable: true });
    Object.defineProperty(chatMessages, "clientHeight", { value: clientHeight, configurable: true });
    Object.defineProperty(chatMessages, "scrollTop", {
      get: () => scrollTopValue,
      set: scrollTopSetter,
      configurable: true,
    });

    if (hasThinking) {
      const thinking = document.createElement("div");
      thinking.className = "thinking-message";
      chatMessages.appendChild(thinking);
    }

    const botMessage = document.createElement("div");
    botMessage.className = "bot-message";
    botMessage.innerHTML = TRACE_HTML;
    chatMessages.appendChild(botMessage);
    document.body.appendChild(chatMessages);

    const list = chatMessages.querySelector<HTMLElement>(".web-search-sources__list");
    if (list) {
      Object.defineProperty(list, "scrollHeight", { value: 240, configurable: true });
      list.getBoundingClientRect = () => ({ height: 240, width: 0 }) as DOMRect;
    }

    const details = chatMessages.querySelector<HTMLDetailsElement>("details.web-search-sources--trace")!;
    details.open = true;

    cleanup = bindAnswerTraceResize(details) ?? null;

    return { scrollTopSetter };
  }

  it("scrolls to the bottom once the animation settles when near the bottom and thinking is visible", () => {
    const { scrollTopSetter } = mountTraceInChatMessages({ nearBottom: true, hasThinking: true });

    // ステップが高さ 50px 増えた通知を発火する
    // Fire a notification that the steps list grew by 50 px
    capturedResizeCallback?.([{ contentRect: { height: 50 } }]);
    expect(animations).toHaveLength(1);

    animations[0].finish();

    expect(scrollTopSetter).toHaveBeenCalledWith(1000); // scrollHeight
  });

  it("does not scroll when the user has scrolled away from the bottom", () => {
    const { scrollTopSetter } = mountTraceInChatMessages({ nearBottom: false, hasThinking: true });

    capturedResizeCallback?.([{ contentRect: { height: 50 } }]);
    animations[0]?.finish();

    expect(scrollTopSetter).not.toHaveBeenCalled();
  });

  it("does not scroll when there is no thinking indicator", () => {
    const { scrollTopSetter } = mountTraceInChatMessages({ nearBottom: true, hasThinking: false });

    capturedResizeCallback?.([{ contentRect: { height: 50 } }]);
    animations[0]?.finish();

    expect(scrollTopSetter).not.toHaveBeenCalled();
  });
});
