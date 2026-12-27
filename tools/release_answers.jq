# FTR-0012 (as in Fog Scout, FSC-0024): is this what GitHub was asked for? (.github/workflows/build.yml, job "release")
#     gh api ... | jq -s --arg what releases|refs -f tools/release_answers.jq
# One JSON document, a list, and every entry has the fields the job reads, each of its kind: then the list comes out as it
# is. Anything else is an error – an answer nobody can read must not mean "there is no such release".
def text: type == "string";
def file: type == "object" and (.name | text) and (.state | text);
def release: type == "object" and (.tag_name | text) and (.draft | type == "boolean")
  and (.prerelease | type == "boolean") and (.assets | type == "array" and all(.[]; file));
def tag: type == "object" and (.ref | text) and (.object | type == "object" and (.type | text) and (.sha | text));
if length != 1 then error("not one JSON document") else .[0] end
| if type != "array" then error("no list") else . end
| if all(.[]; if $what == "releases" then release elif $what == "refs" then tag else false end) then .
  else error("an entry without the fields of \($what)") end
