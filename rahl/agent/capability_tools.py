"""Additive registration of RAHL personal-assistant and web-monitor tools."""


def register_capability_tools(registry, personal, web_monitor):
    """Expose existing capabilities through the central controlled registry."""

    registrations = [
        ("personal_context_search",
         "Search personal context by query, optional category and limit.",
         lambda query="", category=None, limit=30:
             personal.search(query=query, category=category, limit=limit),
         "read"),

        ("personal_context_get",
         "Retrieve one personal context entry by category and key.",
         lambda category, key: personal.get(category, key),
         "read"),

        ("personal_context_list",
         "List stored personal context, optionally filtered by category.",
         lambda category=None, limit=100:
             personal.list_context(category=category, limit=limit),
         "read"),

        ("personal_context_summary",
         "Return a summary of stored personal context.",
         lambda: personal.summary(),
         "read"),

        ("personal_context_remember",
         "Store personal context. Requires explicit human approval.",
         lambda category, key, value, priority=3:
             personal.remember(
                 category, key, value,
                 priority=priority, source="agent"
             ),
         "write"),

        ("personal_context_forget",
         "Soft-delete a personal context entry. Requires approval.",
         lambda category, key: personal.forget(category, key),
         "delete"),

        ("personal_activities_list",
         "List personal activities, optionally filtered by status.",
         lambda status="open", limit=100:
             personal.activities(status=status, limit=limit),
         "read"),

        ("personal_activity_add",
         "Create a personal activity. Requires human approval.",
         lambda activity_type, title, description="", due_at=None, priority=3:
             personal.add_activity(
                 activity_type, title, description, due_at, priority
             ),
         "write"),

        ("personal_activity_update",
         "Update a personal activity status. Requires approval.",
         lambda activity_id, status:
             personal.update_activity(activity_id, status),
         "write"),

        ("web_monitor_list",
         "List configured website monitors.",
         lambda: web_monitor.list(),
         "read"),

        ("web_monitor_history",
         "Read the check history for a website monitor.",
         lambda monitor_id, limit=50:
             web_monitor.history(monitor_id, limit=limit),
         "read"),

        ("web_monitor_add",
         "Add a website to monitoring. Requires human approval.",
         lambda url, label="Website": web_monitor.add(url, label),
         "write"),

        ("web_monitor_check",
         "Check a monitored website and record its result. Requires approval.",
         lambda monitor_id: web_monitor.check(monitor_id),
         "write"),

        ("web_monitor_remove",
         "Remove a website monitor and its history. Requires approval.",
         lambda monitor_id: web_monitor.remove(monitor_id),
         "delete"),
    ]

    for name, description, handler, permission in registrations:
        registry.register(
            name=name,
            description=description,
            handler=handler,
            permission=permission,
        )

    return [item[0] for item in registrations]
