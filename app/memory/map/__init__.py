"""Memory Map (decision D7): read-only views of the memory as a graph.

``reader`` opens the database read-only, ``graph`` turns an incident's records
and journal into nodes and edges (optionally as they were at a Replay step),
``dot`` renders the graph as Graphviz DOT in the reference style. The same DOT
is shown in the dashboard and exported for the article.
"""
