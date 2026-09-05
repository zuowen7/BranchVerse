import type { StoryMeta, StoryNode } from '../types'

export const demoStory: StoryMeta = {
  id: 'last-train',
  title: '最后一班列车',
  subtitle: '一个关于离开、留下与错过的雨夜故事',
  description:
    '凌晨零点，暴雨封住了这座城。她拿着一张只去不回的车票，而你只剩下最后几分钟。',
  tags: ['互动剧情', '都市', '多结局'],
  rootId: 'station',
}

export const seedNodes: StoryNode[] = [
  {
    id: 'station',
    parentId: null,
    title: '雨夜站台',
    choiceLabel: '故事开始',
    body:
      '广播第三次提醒末班车即将发车。\n\n她站在黄色安全线外，雨水顺着伞骨滴落。你跑到站台时，她只是看了你一眼。\n\n“你还是来了。”',
    author: 'BranchVerse Demo',
    kind: 'canon',
    likes: 1284,
    createdAt: '2026-09-05T00:00:00Z',
  },
  {
    id: 'board-train',
    parentId: 'station',
    title: '她登上了列车',
    choiceLabel: '什么也不说，让她走',
    body:
      '你想说的话最终没有出口。车门合拢前，她轻轻点了点头。\n\n列车启动，玻璃上的倒影把她的脸切成一片片。你突然意识到，有些告别不会给第二次机会。',
    author: 'BranchVerse Demo',
    kind: 'canon',
    likes: 913,
    createdAt: '2026-09-05T00:01:00Z',
  },
  {
    id: 'ask-stay',
    parentId: 'station',
    title: '你叫住了她',
    choiceLabel: '告诉她：别走',
    body:
      '“等一下。”\n\n你的声音盖过了广播。她停在车门前，却没有回头。\n\n“给我一个留下来的理由。”',
    author: 'Mori',
    kind: 'community',
    likes: 2641,
    createdAt: '2026-09-05T00:02:00Z',
  },
  {
    id: 'run-away',
    parentId: 'station',
    title: '一起逃离站台',
    choiceLabel: '抓住她的手，往反方向跑',
    body:
      '你没有解释，只是拉住她的手冲下站台。身后的列车关门，灯光一节一节从你们身边划走。\n\n她喘着气笑了：“你疯了吗？”\n\n“可能吧。”',
    author: 'Natsu',
    kind: 'community',
    likes: 1748,
    createdAt: '2026-09-05T00:03:00Z',
  },
  {
    id: 'ten-years',
    parentId: 'board-train',
    title: '十年后的重逢',
    choiceLabel: '十年后，再去那座车站',
    body:
      '十年后，同一场雨又落在这座城。你站在翻修后的站台，看到一个熟悉的人影从对面走来。\n\n这一次，她先开了口。\n\n“好久不见。”',
    author: 'BranchVerse Demo',
    kind: 'canon',
    likes: 2017,
    createdAt: '2026-09-05T00:04:00Z',
    ending: true,
  },
  {
    id: 'never-meet',
    parentId: 'board-train',
    title: '没有后来的后来',
    choiceLabel: '把那晚留在记忆里',
    body:
      '你们后来都去了新的城市，有了新的生活。\n\n偶尔听见列车进站的声音，你还是会想起那个雨夜。但故事没有重逢，也没有反转。\n\n有些路线，只走一次。',
    author: 'BranchVerse Demo',
    kind: 'canon',
    likes: 887,
    createdAt: '2026-09-05T00:05:00Z',
    ending: true,
  },
  {
    id: 'reason',
    parentId: 'ask-stay',
    title: '一个不完美的理由',
    choiceLabel: '“因为我不想以后后悔。”',
    body:
      '她终于转过身。\n\n“这算什么理由？”\n\n“不是让你留下来替我负责。只是至少今晚，我们把话说完。”\n\n车门在她身后关闭。她没有上车。',
    author: 'Mori',
    kind: 'community',
    likes: 3320,
    createdAt: '2026-09-05T00:06:00Z',
  },
  {
    id: 'silent-hug',
    parentId: 'ask-stay',
    title: '没有台词的答案',
    choiceLabel: '走过去抱住她',
    body:
      '你向前一步。她先是僵住，随后慢慢放下了手里的车票。\n\n广播宣布列车已经出发。\n\n你们谁也没有说话，但至少这一晚，故事还没有结束。',
    author: 'Yue',
    kind: 'community',
    likes: 1944,
    createdAt: '2026-09-05T00:07:00Z',
  },
  {
    id: 'night-city',
    parentId: 'run-away',
    title: '凌晨一点的城市',
    choiceLabel: '去一家通宵便利店',
    body:
      '你们坐在便利店门口吃加热过头的饭团。雨小了，路灯把积水照成橙色。\n\n她忽然问：“那明天怎么办？”\n\n你看着她：“明天的剧情，明天再写。”',
    author: 'Natsu',
    kind: 'community',
    likes: 2306,
    createdAt: '2026-09-05T00:08:00Z',
    ending: true,
  },
]
