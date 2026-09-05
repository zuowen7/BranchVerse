import { demoStory, seedNodes } from './demoStory'
import type { StoryBundle, StoryNode } from '../types'

function withSeedProvenance(nodes: StoryNode[]): StoryNode[] {
  const map = new Map(nodes.map((node) => [node.id, node]))
  return nodes.map((node) => {
    if (node.kind === 'canon' || !node.parentId) return node
    const parent = map.get(node.parentId)
    let depth = 1
    let cursor = parent
    while (cursor && cursor.kind !== 'canon') {
      depth += 1
      cursor = cursor.parentId ? map.get(cursor.parentId) : undefined
    }
    return {
      ...node,
      provenance: {
        branchedFromNodeId: node.parentId,
        branchedFromAuthorId: parent?.authorId,
        branchedFromBranchRootId: parent && parent.kind !== 'canon' ? parent.id : undefined,
        branchRootId: node.id,
        depth,
      },
    }
  })
}

const enrichedLastTrainBase: StoryNode[] = seedNodes.map((node) => ({
  ...node,
  storyId: demoStory.id,
  authorId:
    node.author === 'BranchVerse Demo'
      ? 'branchverse-demo'
      : `seed-${node.author.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`,
  plays: Math.max(node.likes * 3, 120),
  completions: node.ending ? Math.max(Math.floor(node.likes * 0.68), 40) : 0,
}))

const enrichedLastTrain = withSeedProvenance(enrichedLastTrainBase)

const lunarMeta = {
  id: 'lunar-echo',
  title: '月面回声',
  subtitle: '一段来自月球背面的异常信号',
  description:
    '月面基地断联前发回一段不可能存在的语音。你是值班通信员，也是唯一听见那句话的人。',
  tags: ['科幻', '悬疑', '互动剧情'],
  rootId: 'lunar-signal',
  creator: 'BranchVerse Lab',
  releaseLabel: '实验故事',
}

const lunarNodesBase: StoryNode[] = [
  {
    id: 'lunar-signal',
    storyId: 'lunar-echo',
    parentId: null,
    title: '凌晨 03:17 的信号',
    choiceLabel: '开始接收',
    body:
      '月面基地“阿尔忒弥斯-7”已经失联六小时。\n\n凌晨 03:17，你的控制台突然亮起一条窄带信号。频率来自基地备用天线，但编码协议属于二十年前已经淘汰的版本。\n\n耳机里只有一句话：\n\n“不要回答我们。”',
    author: 'BranchVerse Lab',
    authorId: 'branchverse-lab',
    kind: 'canon',
    likes: 3860,
    plays: 18200,
    completions: 0,
    createdAt: '2026-09-05T01:00:00Z',
  },
  {
    id: 'decode-packet',
    storyId: 'lunar-echo',
    parentId: 'lunar-signal',
    title: '继续解码',
    choiceLabel: '把原始包导入解码器',
    body:
      '你绕过值班系统，把原始数据送进离线解码器。波形被拆成一百二十七段，每一段都带着同一个时间戳：明天凌晨 03:17。\n\n最后一段不是语音，而是一张基地舱内照片。照片里，值班席上坐着一个和你一模一样的人。',
    author: 'BranchVerse Lab',
    authorId: 'branchverse-lab',
    kind: 'canon',
    likes: 2740,
    plays: 11940,
    completions: 0,
    createdAt: '2026-09-05T01:01:00Z',
  },
  {
    id: 'report-command',
    storyId: 'lunar-echo',
    parentId: 'lunar-signal',
    title: '上报指挥中心',
    choiceLabel: '立刻上报，不私自处理',
    body:
      '你把信号完整转发给指挥中心。十分钟后，频道被接管，所有原始记录被标记为机密。\n\n一名陌生主管只问了你一句：“你有没有回答它？”\n\n你还没来得及回答，耳机里又响起第二个声音：“你已经回答了。”',
    author: 'Lin',
    authorId: 'seed-lin',
    kind: 'community',
    likes: 4215,
    plays: 14100,
    completions: 0,
    createdAt: '2026-09-05T01:02:00Z',
  },
  {
    id: 'reply-signal',
    storyId: 'lunar-echo',
    parentId: 'lunar-signal',
    title: '违背警告',
    choiceLabel: '向信号回复：你们是谁？',
    body:
      '你按下发射键，只说了四个字：“你们是谁？”\n\n频道安静了七秒。\n\n随后，控制台上所有未连接网络的终端同时弹出一行文字：\n\n“现在我们知道你是谁了。”',
    author: 'Aster',
    authorId: 'seed-aster',
    kind: 'community',
    likes: 6021,
    plays: 20800,
    completions: 0,
    createdAt: '2026-09-05T01:03:00Z',
  },
  {
    id: 'tomorrow-file',
    storyId: 'lunar-echo',
    parentId: 'decode-packet',
    title: '来自明天的文件',
    choiceLabel: '打开照片的隐藏元数据',
    body:
      '照片的隐藏元数据里嵌着一段轨道参数。你把它导入模拟器，得到一条不存在于当前数据库的返回轨道。\n\n轨道终点不是地球，而是你所在的通信站。\n\n到达时间：明天凌晨 03:17。',
    author: 'BranchVerse Lab',
    authorId: 'branchverse-lab',
    kind: 'canon',
    likes: 3188,
    plays: 10200,
    completions: 2160,
    createdAt: '2026-09-05T01:04:00Z',
    ending: true,
  },
  {
    id: 'cut-power',
    storyId: 'lunar-echo',
    parentId: 'reply-signal',
    title: '切断整个机房',
    choiceLabel: '拉下总闸',
    body:
      '你拉下总闸。屏幕熄灭，空调停转，机房第一次完全安静。\n\n三秒后，你自己的手机亮了起来。\n\n没有信号，没有 Wi-Fi，但屏幕上仍然出现同一句话：\n\n“太晚了。”',
    author: 'Aster',
    authorId: 'seed-aster',
    kind: 'community',
    likes: 5312,
    plays: 16400,
    completions: 4010,
    createdAt: '2026-09-05T01:05:00Z',
    ending: true,
  },
  {
    id: 'deny-heard',
    storyId: 'lunar-echo',
    parentId: 'report-command',
    title: '否认',
    choiceLabel: '告诉主管：我什么都没听见',
    body:
      '“我什么都没听见。”\n\n电话那头沉默了很久。\n\n“很好。”主管说，“那你应该不知道，我们三分钟前也收到了你的声音。”\n\n录音开始播放。里面的你正在说一句你从未说过的话：\n\n“不要相信凌晨 03:17 之前的我。”',
    author: 'Lin',
    authorId: 'seed-lin',
    kind: 'community',
    likes: 4577,
    plays: 12800,
    completions: 3620,
    createdAt: '2026-09-05T01:06:00Z',
    ending: true,
  },
]

const lunarNodes = withSeedProvenance(lunarNodesBase)

export const seedStories: StoryBundle[] = [
  {
    meta: {
      ...demoStory,
      creator: 'BranchVerse Demo',
      releaseLabel: '首个 Demo',
    },
    nodes: enrichedLastTrain,
  },
  {
    meta: lunarMeta,
    nodes: lunarNodes,
  },
]
