# Common English stop words to exclude from word frequency analysis.
# Without filtering these, the /dictionary top-10 would always be dominated
# by function words like "the", "a", "of" — producing meaningless lookups.
# This list is a curated subset of the NLTK English stop words corpus.

STOP_WORDS: frozenset[str] = frozenset(
    {
        # Articles
        "a", "an", "the",
        # Conjunctions
        "and", "but", "or", "nor", "for", "yet", "so",
        # Prepositions
        "in", "on", "at", "to", "from", "by", "of", "with", "about",
        "against", "between", "into", "through", "during", "before",
        "after", "above", "below", "up", "down", "out", "off", "over",
        "under", "again", "further", "then", "once", "upon",
        # Pronouns
        "i", "me", "my", "myself", "we", "our", "ours", "ourselves",
        "you", "your", "yours", "yourself", "yourselves",
        "he", "him", "his", "himself", "she", "her", "hers", "herself",
        "it", "its", "itself", "they", "them", "their", "theirs",
        "themselves", "what", "which", "who", "whom", "this", "that",
        "these", "those",
        # Common verbs
        "is", "are", "was", "were", "be", "been", "being",
        "have", "has", "had", "having", "do", "does", "did", "doing",
        "will", "would", "could", "should", "may", "might", "shall",
        "can", "need", "dare", "ought", "used",
        # Negations & auxiliaries
        "not", "no", "nor", "neither",
        # Determiners & filler words
        "all", "both", "each", "few", "more", "most", "other", "some",
        "such", "than", "too", "very", "just", "also", "only", "own",
        "same", "so", "as", "if", "when", "where", "why", "how",
        "any", "every", "either", "much", "many", "little", "less",
        "least", "else", "here", "there", "while", "although",
        "because", "since", "until", "unless", "whether", "though",
        "even", "still", "already", "now", "then", "never", "always",
        "often", "usually", "sometimes", "rarely",
    }
)
