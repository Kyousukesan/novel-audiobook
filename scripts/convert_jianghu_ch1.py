"""将《第1章 我收服江湖宝贝了》转换为双引擎有声书 MP3。"""

from __future__ import annotations

import argparse
import argparse
import re
import shutil
import time
from pathlib import Path

from novel_tts.audio import AudioPostProcessor
from novel_tts.config import load_config
from novel_tts.engines import MossTTSDEngine, MossTTSEngine
from novel_tts.models import DialogueBatch, EngineType, ScriptSegment, SegmentType


# 精校后的第1章剧本：(type, speaker_id, text)
# 连续旁白已按自然语义合并；纯标点台词已转为停顿；日文汉字/数字已做中文口语可读性规范
CH1_SCRIPT: list[tuple[str, str, str]] = [
    ("narration", "N001", "第一卷，第1章，我收服江湖宝贝了。2001年，东京都新宿区，旧式沿街小楼。"),
    ("dialogue", "S002", "景介大师，只要画上这道符文，就能让藤田会长爱上我吗？"),
    ("narration", "N001", "陪酒女美月低头看着身下，面露期待。微光洒在她的腰肢上，透出令人迷乱的粉白。"),
    ("dialogue", "S001", "当然有用，这可是百年家传符文。"),
    ("narration", "N001", "景介手握画笔，一脸正气。"),
    ("dialogue", "S001", "当年我们家祖上还是太医时，马皇后就用的这玩意，把老朱迷得要死要活的。"),
    ("narration", "N001", "美月虽然不知道马皇后和老朱是谁，但百年家传和太医她还是能听懂的。"),
    ("dialogue", "S002", "太好了，只是大师，我该怎么使用它呢……"),
    (
        "narration",
        "N001",
        "昏暗的房间里，美月涂着樱桃色美甲的白皙小脚，踢开床头的一字带高跟鞋，光着踩在了微凉地板上。"
        "一双美目盯着面前的男人，猫步轻挑悄然靠近，将身体贴了上去。"
        "不愧是顶级公关俱乐部出身，这小技巧，夯爆了。景介不由得在心里赞叹了一番，保持微笑道：",
    ),
    (
        "dialogue",
        "S001",
        "这个呀，使用起来是要配合咒语的。到时候你记得盯着藤田会长的眼睛，温柔地念出来。你记好了，咒语一共三个字，叫妈妈。",
    ),
    ("narration", "N001", "美月愣了一下，眼中刚酝酿好的情绪顿时消散，取而代之的是迷茫和疑惑："),
    ("dialogue", "S002", "景介君，你说什么？"),
    ("narration", "N001", "景介则是仍旧一副风轻云淡的高人模样，耐心解释。"),
    (
        "dialogue",
        "S001",
        "美月酱，这是来自中国隐世村落瓦罗兰村的古老语言。虽然听起来和日语很像，但在中文里，这句咒语的意思是：沉沦吧，我的爱人。你就放心用，效果包好的。",
    ),
    (
        "narration",
        "N001",
        "景介说的是实话。昨晚，他找道上兄弟打听了一番，得知了藤田会长的隐秘爱好。"
        "当然，这个爱好，在景介穿越之前的世界，已经不算小众了。只是在这个时代，如此新奇的玩法，很多陪酒女根本没有开发出来。"
        "教焚决了属于是。不过百年家传符文倒是他瞎编的。毕竟，这里是个没有超凡力量存在的世界，自己也只是个三流江湖骗子。",
    ),
    ("dialogue", "S002", "那我试试吧。"),
    ("narration", "N001", "看景介如此自信的样子，美月半信半疑地接受了这个解释。一单做成，景介不禁松了一口气。"),
    ("dialogue", "S001", "挣到钱了啊……"),
    (
        "narration",
        "N001",
        "一天前，他意外穿越到这具和他同名的华人身体里。原身经营着一家名为风波馆的老旧风水堂，主要客户覆盖新宿区的各种下九流。"
        "业务包括但不限于看风水、问手相、赌运逆转、皮鞭开光、给对家牛郎下降头。"
        "这种生意，照理说，是有赚头的。可惜的是，原身是个赌狗。他在柏青哥店输红了眼，找本地的大黑帮借了高利贷，本想绝境放手一搏。"
        "喜闻乐见的，失败了。欠款从最初的两千万日元，日息三个点，利滚利，不到一个月，变成了五千万的吃人天价。",
    ),
    (
        "narration",
        "N001",
        "这钱他根本还不起。风波馆门店勉强值两千万，不动产权利书已经被黑帮暂时拿走了。剩下的三千万缺口，则需要他在圣诞节前凑齐。"
        "还不上的话，就先砍了两边胳膊，再拉去打生桩。这并非是在吓唬人，2001年，日本黑帮正处在经济崩盘和地盘争夺的叠加期，暴力烈度极高。"
        "闹市火并、医院枪击、纵火屠场等恶性事件几乎周周都有发生。"
        "遗憾的是，距离圣诞节只剩一个星期了，原身似乎运气不太好，拼了命也只攒够了一千万。更蠢的是，他拿着这笔钱，再一次去赌了。"
        "结局当然没有意外，赌狗不得好死。看着空空如也的银行卡，本就寡身一人的原身，终于顶不住恐惧，烧炭自杀了。"
        "配合另一个世界熬夜猝死的景介，才完成了这次穿越。",
    ),
    ("narration", "N001", "三千万日元啊……景介看着面前身材曼妙的美月，顿感索然无味。人只有在吃饱喝足后，才有精力思考其他欲望。马斯洛还在追我。"),
    ("dialogue", "S001", "美月酱，魅惑符文绘制的手工费用，加上法力消耗费和材料费，盛惠二十万日元。"),
    (
        "narration",
        "N001",
        "景介期待地搓了搓手。二十万日元，大致相当于前世一万左右的购买力。对于这种开在新宿的风水堂来说，收费并不算昂贵。"
        "不过，蚊子腿虽少也是肉。大不了攒点路费，润之。只是，听到这个价格后，美月的脸色也一下变得复杂起来。",
    ),
    ("dialogue", "S002", "那个，景介君，我最近刚做了医美诶。手头可能有一点点缺钱。不过你放心，拿下藤田会长后，我会赚到很多很多的钱！所以，这次能不能……"),
    (
        "narration",
        "N001",
        "美月媚眼如丝，越贴越近，纤细小手也不老实起来。景介一看到手的二十万要飞走，赶忙极力抵抗。"
        "不是，你缺钱，我还缺钱呢。爽一次和活下去，景介扪心自问还是能分得清的。只是关键时刻，他却猛地感觉眼前一阵恍惚。",
    ),
    ("dialogue", "S001", "这是……唔……好奇怪的感觉。"),
    (
        "narration",
        "N001",
        "景介的视网膜里突然多出了一个奇怪的白色面板。"
        "已近距离识别到江湖宝贝，正在开启图鉴。江湖宝贝图鉴已启动。持有人：景介。"
        "当前已解锁图鉴数量：一百五十一分之零。全图鉴奖励：先天一炁，未解锁。职业：风水师。技能：无。道具：无。",
    ),
    ("narration", "N001", "什么东西？景介愣了一下，还以为是幻觉，下意识地看向身下的美月。随着他的视线移动，美月的身上，也弹出了同样的信息面板。"),
    (
        "narration",
        "N001",
        "八级，魅魔，清水美月。状态：未收服。技能：欲望操控。"
        "收服方式一：坚持对她收取高昂服务费用，成为客户关系。奖励：价值二十万日元的二手爱马仕女包。"
        "收服方式二：放弃对她收取高昂服务费用，成为朋友关系。奖励：高端魅魔体验一次。"
        "收服方式三：成为她的风水谋士，与她完成互助契约。可借此认识藤田会长，将风水业务拓展至精英阶级。奖励：随机风水师职业技能。",
    ),
    ("dialogue", "S001", "卧槽！收集图鉴？这我熟啊，老训练家了。统子哥，你来的好晚……"),
    (
        "narration",
        "N001",
        "景介先是诧异了一会儿，随后不由得兴奋起来。唯一令他感到有些哭笑不得的是，这图鉴里的，似乎不是什么神奇的可爱精灵，而是奇奇怪怪的江湖人士。"
        "但无所谓了，拿奖励要紧。景介目光死死盯着全图鉴奖励一栏，那里写着先天一炁。难道真能修仙？"
        "带着激动，他开始仔细看面板里的收服方式。根据自己的不同选择，看起来可以得到不同的好处。",
    ),
    ("dialogue", "S001", "选择方式一，自己能够得到当前急需的钱，这是稳稳的幸福感。方式二的高端魅魔体验看着也不错，但是真的值二十万吗？方式三，随机风水师职业技能？这是什么？"),
    ("narration", "N001", "还未来得及做出选择，景介的思绪突然被打断。他被美月一把抓住。那双化了精致眼妆的美目，正温柔地盯着景介的双眼。"),
    ("dialogue", "S002", "叫妈妈。"),
    (
        "narration",
        "N001",
        "美月用上了刚学会的杀招，温柔的声音在景介耳垂边响起。"
        "景介心脏一阵巨颤，只感觉自己的大脑越来越恍惚，强烈的迷醉感传来。"
        "身体某处的阀门仿佛被打开，他忍不住就要去点面板上的高端魅魔体验。",
    ),
    ("dialogue", "S001", "该死，是这个魅魔的技能，欲望操控！"),
]


def _resolve_narrator_voice(narrator_voice: Path | None) -> Path:
    if narrator_voice is not None:
        return narrator_voice
    for candidate in (Path("data/voices/kamiya_narrator.wav"), Path("data/voices/N001_narrator.wav")):
        if candidate.exists():
            return candidate
    return Path("third_party/MOSS-TTS/assets/audio/reference_zh.wav")


def prepare_reference_voices(
    tts_engine: MossTTSEngine,
    voice_dir: Path,
    narrator_voice: Path | None = None,
) -> tuple[Path, str, Path, str, Path]:
    """用 MOSS-TTS 1.7B 基于官方音色先生成 100% 音字对齐的参考音频，避免 TTSD 克隆吞字。"""
    voice_dir.mkdir(parents=True, exist_ok=True)
    ref_narrator_src = _resolve_narrator_voice(narrator_voice)
    ref_male_src = Path("third_party/MOSS-TTS/assets/audio/reference_zh_0.wav")
    ref_female_src = Path("third_party/MOSS-TTS/assets/audio/reference_zh_1.wav")

    male_wav = voice_dir / "S001_jingsuke_ref.wav"
    male_txt = "你放心，这件事交给我来办，绝对不会出任何差错。"
    female_wav = voice_dir / "S002_mizuki_ref.wav"
    female_txt = "真的吗？那今天晚上就拜托你了。"

    if not male_wav.exists():
        tts_engine.synthesize_segment(
            ScriptSegment(
                segment_id="ref_s001",
                index=0,
                type=SegmentType.NARRATION,
                speaker_id="S001",
                text=male_txt,
                engine=EngineType.MOSS_TTS,
                reference_audio=str(ref_male_src),
            ),
            male_wav,
        )
    if not female_wav.exists():
        tts_engine.synthesize_segment(
            ScriptSegment(
                segment_id="ref_s002",
                index=0,
                type=SegmentType.NARRATION,
                speaker_id="S002",
                text=female_txt,
                engine=EngineType.MOSS_TTS,
                reference_audio=str(ref_female_src),
            ),
            female_wav,
        )
    return male_wav, male_txt, female_wav, female_txt, ref_narrator_src


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="将《第1章 我收服江湖宝贝了》转换为有声书 MP3。")
    parser.add_argument(
        "--narration-only",
        action="store_true",
        help="仅生成旁白（跳过 MOSS-TTSD 对白），输出旁白版 MP3。",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="忽略已有分段 wav 缓存，强制重新合成。",
    )
    parser.add_argument("--narrator-voice", type=Path, default=None, help="自定义旁白参考音频路径")
    parser.add_argument("--out-dir", type=Path, default=Path("data/outputs/jianghu_ch1"), help="输出目录")
    parser.add_argument("--reuse-dialogue-from", type=Path, default=None, help="从已有目录复用已生成的对白片段")
    parser.add_argument("--output-name", type=str, default="", help="输出 MP3 文件名")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    cfg = load_config("configs/default.yaml")
    out_dir = args.out_dir
    seg_dir = out_dir / "segments"
    seg_dir.mkdir(parents=True, exist_ok=True)

    tts_engine = MossTTSEngine(cfg.engines.moss_tts)
    print("==> [1/3] 加载 MOSS-TTS 1.7B：生成专属参考音频 & 全章旁白...")
    t0 = time.perf_counter()
    tts_engine.load()
    if args.narration_only:
        ref_narrator = _resolve_narrator_voice(args.narrator_voice)
        male_wav = female_wav = Path()
        male_txt = female_txt = ""
    else:
        male_wav, male_txt, female_wav, female_txt, ref_narrator = prepare_reference_voices(
            tts_engine, Path("data/voices/jianghu"), narrator_voice=args.narrator_voice
        )

    # 构建完整 Segment 列表
    ordered_wavs: list[Path] = []
    dialogue_items: list[tuple[int, ScriptSegment, Path]] = []

    for idx, (seg_type_str, speaker_id, text) in enumerate(CH1_SCRIPT, start=1):
        if args.narration_only and seg_type_str != "narration":
            continue

        wav_path = seg_dir / f"{idx:03d}_{speaker_id}.wav"
        ordered_wavs.append(wav_path)

        if seg_type_str == "narration":
            seg = ScriptSegment(
                segment_id=f"ch1_{idx:03d}",
                index=idx,
                type=SegmentType.NARRATION,
                speaker_id=speaker_id,
                text=text,
                engine=EngineType.MOSS_TTS,
                reference_audio=str(ref_narrator),
            )
            if args.force or not wav_path.exists():
                dur = tts_engine.synthesize_segment(seg, wav_path)
                print(f"    [旁白 {idx:03d}] {len(text)}字 -> {dur}ms")
        else:
            if not args.force and not wav_path.exists() and args.reuse_dialogue_from:
                src_dlg = args.reuse_dialogue_from / wav_path.name
                if src_dlg.exists():
                    shutil.copy2(src_dlg, wav_path)
            ref_a = str(male_wav if speaker_id == "S001" else female_wav)
            ref_t = male_txt if speaker_id == "S001" else female_txt
            seg = ScriptSegment(
                segment_id=f"ch1_{idx:03d}",
                index=idx,
                type=SegmentType.DIALOGUE,
                speaker_id=speaker_id,
                text=text,
                engine=EngineType.MOSS_TTSD,
                reference_audio=ref_a,
                reference_text=ref_t,
            )
            if args.force or not wav_path.exists():
                dialogue_items.append((idx, seg, wav_path))

    tts_engine.unload()
    print(f"    旁白阶段完成，耗时 {time.perf_counter() - t0:.1f}s")

    # 2. 加载 MOSS-TTSD 8B (int4) 生成全部缺失的角色对白
    if dialogue_items:
        print(f"==> [2/3] 加载 MOSS-TTSD v1.0 8B ({cfg.engines.moss_ttsd.quantization})：生成 {len(dialogue_items)} 段角色对白...")
        t1 = time.perf_counter()
        ttsd_engine = MossTTSDEngine(cfg.engines.moss_ttsd)
        ttsd_engine.load()
        for idx, seg, wav_path in dialogue_items:
            if args.force or not wav_path.exists():
                batch = DialogueBatch(segments=[seg], speaker_to_slot={seg.speaker_id: "S1"})
                dur = ttsd_engine.synthesize_dialogue_batch(batch, wav_path)
                print(f"    [对白 {idx:03d} {seg.speaker_id}] {len(seg.text)}字 -> {dur}ms")
        ttsd_engine.unload()
        print(f"    对白阶段完成，耗时 {time.perf_counter() - t1:.1f}s")
    else:
        print("==> [2/3] 跳过对白合成（仅旁白模式或已复用缓存）。")

    # 3. FFmpeg 响度统一与章节拼接
    print("==> [3/3] FFmpeg 响度统一 (-16 LUFS) 与全章拼接导出...")
    default_name = "ch1_我收服江湖宝贝了_旁白版.mp3" if args.narration_only else "ch1_我收服江湖宝贝了.mp3"
    out_name = args.output_name or default_name
    final_mp3 = out_dir / out_name
    AudioPostProcessor(cfg.audio).concat_to_chapter(ordered_wavs, final_mp3, pause_ms=300)
    print(f"==> 第1章有声书已生成: {final_mp3} ({final_mp3.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
