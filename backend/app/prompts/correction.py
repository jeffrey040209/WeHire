"""The one retry message sent back to the model when its reply fails the backend checks."""
CORRECTION = ("An earlier reply to this request could not be used. Problems found (field paths only): {issues}\n"
    "Reply again with the complete answer as one JSON object that follows the schema and rules above: not an "
    "array, no code fence, no text outside the JSON, only the keys the schema allows, and every quote copied "
    "exactly from the cited source.")

# Added when the rejected reply was a JSON array: the most common slip, and one a generic message did not fix.
ARRAY_REPLY = ("That reply was a JSON array at the top level. Do not send a list: send one JSON object whose keys are "
    "exactly those named under Reply shape in the instructions, and put the items inside the matching key.")
