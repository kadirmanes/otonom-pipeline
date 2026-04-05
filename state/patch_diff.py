class PatchDiff:
    def generate(self, original: str, modified: str) -> list:
        original_lines = original.splitlines()
        modified_lines = modified.splitlines()

        # Build LCS table
        m, n = len(original_lines), len(modified_lines)
        table = [[0] * (n + 1) for _ in range(m + 1)]
        for i in range(1, m + 1):
            for j in range(1, n + 1):
                if original_lines[i - 1] == modified_lines[j - 1]:
                    table[i][j] = table[i - 1][j - 1] + 1
                else:
                    table[i][j] = max(table[i - 1][j], table[i][j - 1])

        # Backtrack to produce diff
        diff = []
        i, j = m, n
        while i > 0 or j > 0:
            if i > 0 and j > 0 and original_lines[i - 1] == modified_lines[j - 1]:
                i -= 1
                j -= 1
            elif j > 0 and (i == 0 or table[i][j - 1] >= table[i - 1][j]):
                diff.append("+ " + modified_lines[j - 1])
                j -= 1
            else:
                diff.append("- " + original_lines[i - 1])
                i -= 1

        diff.reverse()
        return diff
