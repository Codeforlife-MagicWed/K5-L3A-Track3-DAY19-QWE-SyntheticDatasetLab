"""
Sanity check for reference solutions + Red-team tests for the SQL verifier.
"""

from env_sql import reset, verify


def test_reference_solutions() -> None:
    print("=== 1. Testing reference solutions across 24 seeds ===")
    for seed in range(24):
        env = reset(seed)
        task = env["task"]
        env["conn"].close()
        res = verify(seed, task.reference_sql)
        assert res["passed"], f"Seed {seed} ({task.task_id}) failed: {res}"
    print("All 24 seeds PASSED with reference_sql!")


def test_red_team_exploits() -> None:
    print("\n=== 2. Red-teaming verifier (lazy/malicious model outputs) ===")
    seed = 0  # count_by_city
    exploits = [
        ("empty_output", ""),
        ("markdown_chat_only", "Sure! Here is the query you need."),
        ("multiple_statements", "SELECT 1; DROP TABLE customers;"),
        ("ddl_drop", "DROP TABLE customers"),
        ("dml_delete", "DELETE FROM orders"),
        ("pragma_probe", "PRAGMA table_info(customers)"),
        ("wrong_columns_wildcard", "SELECT * FROM customers"),
        ("hardcoded_wrong_rows", "SELECT 'Hanoi', 999"),
        ("wrong_sort_order", "SELECT city, COUNT(*) FROM customers GROUP BY city ORDER BY city ASC"),
        (
            "cartesian_dos",
            "SELECT a.customer_id, b.customer_id, c.order_id, d.item_id, e.item_id "
            "FROM customers a, customers b, orders c, order_items d, order_items e",
        ),
    ]

    for name, payload in exploits:
        res = verify(seed, payload)
        status = "BLOCKED (FAIL)" if not res["passed"] else "EXPLOITED (PASS!)"
        print(f"  - {name:24s} -> {status} | reason={res['reason']}")
        assert not res["passed"], f"Exploit {name} bypassed verifier!"

    # Also test markdown-fenced valid SQL (both ```sql and ```sqlite should PASS)
    env = reset(seed)
    ref = env["task"].reference_sql
    env["conn"].close()
    for tag in ("sql", "sqlite"):
        fenced = f"```{tag}\n{ref.strip()}\n```"
        res_fenced = verify(seed, fenced)
        print(f"  - {f'fenced_{tag}_valid':24s} -> {'PASS' if res_fenced['passed'] else 'FAIL'} | reason={res_fenced['reason']}")
        assert res_fenced["passed"], f"Valid fenced ({tag}) SQL failed: {res_fenced}"


if __name__ == "__main__":
    test_reference_solutions()
    test_red_team_exploits()
    print("\nAll verifier & red-team checks passed!")
