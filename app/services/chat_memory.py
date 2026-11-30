"""Private chats stay in Mongo. Only committed business records enter Qdrant.

Legacy transcript vectors are deliberately not queried. Use context_index for
role-filtered business recall; old private-chat collections may be deleted by
the explicit maintenance command documented in docs/DEPLOYMENT.md.
"""


def index_turn(user_id, thread_id, first_message_index, messages):
    return False


def recall(thread, query):
    return []
