import numpy as np

NEG_INF = -np.inf
FILLER_COST = 0.1


class AlignmentError(ValueError):
    pass


def ctc_viterbi(log_probs, targets, blank):
    log_probs = np.asarray(log_probs, dtype=np.float64)
    T = log_probs.shape[0]
    L = len(targets)
    if L == 0:
        return np.full(T, -1), float(log_probs[:, blank].sum())

    ext = np.full(2 * L + 1, blank, dtype=np.int64)
    ext[1::2] = targets
    S = len(ext)
    skip_ok = np.zeros(S, dtype=bool)
    skip_ok[2:] = (ext[2:] != blank) & (ext[2:] != ext[:-2])

    alpha = np.full(S, NEG_INF)
    alpha[0] = log_probs[0, blank]
    alpha[1] = log_probs[0, ext[1]]
    back = np.zeros((T, S), dtype=np.int8)

    for t in range(1, T):
        prev1 = np.concatenate(([NEG_INF], alpha[:-1]))
        prev2 = np.concatenate(([NEG_INF, NEG_INF], alpha[:-2]))
        prev2[~skip_ok] = NEG_INF
        stacked = np.stack([alpha, prev1, prev2])
        back[t] = stacked.argmax(axis=0)
        alpha = stacked.max(axis=0) + log_probs[t, ext]

    end = S - 1 if S == 1 or alpha[S - 1] >= alpha[S - 2] else S - 2
    if not np.isfinite(alpha[end]):
        raise AlignmentError(f"{T} frames cannot fit {L} tokens")

    path = np.empty(T, dtype=np.int64)
    s = end
    for t in range(T - 1, -1, -1):
        path[t] = s
        s -= int(back[t, s])
    frame_token = np.where(path % 2 == 1, (path - 1) // 2, -1)
    return frame_token, float(alpha[end])


def locate(log_probs, groups, blank):
    log_probs = np.asarray(log_probs, dtype=np.float64)
    T, V = log_probs.shape
    tokens = sum(len(g) for g in groups)
    if not groups or not all(groups) or T < tokens:
        raise AlignmentError(f"{T} frames cannot fit {tokens} tokens")

    cols, allow2, owner, first = [V], [False], [-1], []
    for g, targets in enumerate(groups):
        ext = np.full(2 * len(targets) + 1, blank, dtype=np.int64)
        ext[1::2] = targets
        skip = np.zeros(len(ext), dtype=bool)
        skip[1] = True
        skip[2:] = (ext[2:] != blank) & (ext[2:] != ext[:-2])
        first.append(len(cols))
        cols += ext.tolist()
        allow2 += skip.tolist()
        owner += [g if i % 2 else -1 for i in range(len(ext))]
        cols.append(V)
        allow2.append(True)
        owner.append(-1)
    cols, allow2, owner = np.array(cols), np.array(allow2), np.array(owner)
    S = len(cols)
    emissions = np.concatenate([log_probs, log_probs.max(axis=1, keepdims=True) - FILLER_COST], axis=1)

    alpha = np.full(S, NEG_INF)
    alpha[:3] = emissions[0, cols[:3]]
    back = np.zeros((T, S), dtype=np.int8)
    for t in range(1, T):
        prev1 = np.concatenate(([NEG_INF], alpha[:-1]))
        prev2 = np.concatenate(([NEG_INF, NEG_INF], alpha[:-2]))
        prev2[~allow2] = NEG_INF
        stacked = np.stack([alpha, prev1, prev2])
        back[t] = stacked.argmax(axis=0)
        alpha = stacked.max(axis=0) + emissions[t, cols]

    end = max((S - 1, S - 2, S - 3), key=lambda s: alpha[s])
    if not np.isfinite(alpha[end]):
        raise AlignmentError(f"{T} frames cannot fit {tokens} tokens")

    path = np.empty(T, dtype=np.int64)
    s = end
    for t in range(T - 1, -1, -1):
        path[t] = s
        s -= int(back[t, s])
    spans = []
    for g in range(len(groups)):
        frames = np.flatnonzero(owner[path] == g)
        spans.append((int(frames[0]), int(frames[-1]) + 1))
    return spans


def greedy_decode(log_probs, blank):
    ids = np.asarray(log_probs).argmax(axis=1)
    out = []
    prev = None
    for i in ids:
        if i != prev and i != blank:
            out.append(int(i))
        prev = i
    return out
