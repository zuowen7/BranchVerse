import {
  createRemoteBranch, getRemoteLineage, getRemoteNode, getRemoteReader, getRemoteStory,
  listRemoteNodes, listRemoteStories, recordRemoteEvent, setRemoteLike,
  getCommunityUser, loginCommunityUser, registerCommunityUser, logoutCommunityUser,
  requestVerificationEmail, verifyCommunityEmail,
  type BotCheckAnswer, type RemoteNode, type RemoteStory, type CommunityUser,
} from '../communityApi'
import type { StoryDataSource } from '../domain/dataSource'
import type { CreatorProfile, StoryMeta, StoryNode } from '../types'

export function storyFromApi(story: RemoteStory): StoryMeta {
  return {
    id: story.id, title: story.title, subtitle: story.subtitle, description: story.description,
    tags: story.tags, rootId: story.root_node_id ?? '', ownerId: story.owner_id,
    visibility: story.visibility, nodeCount: story.node_count, communityCount: story.community_count, plays: story.plays,
  }
}

export function nodeFromApi(node: RemoteNode): StoryNode {
  return {
    id: node.id, storyId: node.story_id, parentId: node.parent_id, title: node.title,
    choiceLabel: node.choice_label, body: node.body, author: `@${node.author_id}`, authorId: node.author_id,
    kind: node.kind, ending: node.ending, createdAt: node.created_at, likes: node.likes,
    plays: node.plays, completions: node.completions, hotScore: node.hot_score, viewerHasLiked: node.viewer_has_liked,
    provenance: node.kind !== 'canon' && node.branched_from_node_id && node.branch_root_node_id ? {
      branchedFromNodeId: node.branched_from_node_id, branchRootId: node.branch_root_node_id, depth: node.branch_depth,
    } : undefined,
  }
}

function accountFromApi(user: CommunityUser): CreatorProfile {
  return {
    id: user.id, handle: user.handle, displayName: user.display_name, bio: user.bio,
    joinedAt: user.created_at, email: user.email, emailVerified: user.email_verified,
    accountState: user.account_state, capabilities: user.capabilities,
  }
}

export const communityAuth = {
  me: async () => accountFromApi(await getCommunityUser()),
  login: async (input: { identifier: string; password: string }) => accountFromApi(await loginCommunityUser(input)),
  register: async (input: { handle: string; password: string; displayName?: string; email?: string; botCheck?: BotCheckAnswer | null; companyWebsite?: string }) =>
    accountFromApi(await registerCommunityUser(input)),
  requestVerification: requestVerificationEmail,
  verify: async (token: string) => accountFromApi(await verifyCommunityEmail(token)),
  logout: logoutCommunityUser,
}

export const apiStorySource: StoryDataSource & { getStory(id: string): Promise<StoryMeta> } = {
  listStories: async () => (await listRemoteStories()).map(storyFromApi),
  getStory: async (id) => storyFromApi(await getRemoteStory(id)),
  getNode: async (storyId, nodeId) => {
    const node = await getRemoteNode(nodeId)
    if (node.story_id !== storyId) throw new Error('节点不属于当前故事。')
    return nodeFromApi(node)
  },
  listChoices: async (storyId, parentId, ranking) => (await listRemoteNodes(storyId, ranking, parentId)).map(nodeFromApi),
  getReader: async (storyId: string, nodeId: string, _ranking) => {
    const data = await getRemoteReader(storyId, nodeId)
    // The aggregate carries a public author summary so the reader can show a handle instead of the
    // account id. `author_id` is the wire's internal key; a reader has never had a name for it, and
    // showing one turns the byline into a UUID.
    const names = new Map(data.authors.map(author => [author.id, `@${author.handle}`]))
    const node = (raw: RemoteNode): StoryNode => {
      const mapped = nodeFromApi(raw)
      return { ...mapped, author: names.get(mapped.authorId ?? '') ?? '匿名读者' }
    }
    return {
      story: storyFromApi(data.story),
      node: node(data.current_node),
      choices: data.choices.map(node),
      origin: {
        node: node(data.current_node),
        ancestors: data.lineage.map(node),
        branchRoot: data.branch_root ? node(data.branch_root) : null,
      },
    }
  },
  getLineage: async (storyId, nodeId) => {
    const data = await getRemoteLineage(nodeId)
    if (data.node.story_id !== storyId) throw new Error('来源不属于当前故事。')
    return { node: nodeFromApi(data.node), ancestors: data.ancestors.map(nodeFromApi), branchRoot: data.branch_root ? nodeFromApi(data.branch_root) : null }
  },
  publish: async (input, key) => nodeFromApi(await createRemoteBranch(input, key ?? crypto.randomUUID())),
  like: async (_storyId, nodeId, enabled) => nodeFromApi(await setRemoteLike(nodeId, enabled)),
  events: async (input) => { await recordRemoteEvent(input) },
}
