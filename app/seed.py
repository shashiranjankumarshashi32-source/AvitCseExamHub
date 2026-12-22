"""Idempotent database seeding: 122 curated LeetCode-style Python/Java/SQL problems + demo exams."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from .auth import hash_password
from .db import get_db, new_id, now_iso
from .question_bank_extra import get_extra_problems
from .runner import auto_generate_starter


def _curated_problems() -> list[dict]:
    return [
        # ---- DSA EASY (5) ----
        {
            "id": "prob_two_sum", "title": "Two Sum Indices", "slug": "two-sum-indices",
            "problem_type": "DSA", "difficulty": "Easy", "topic": "Arrays & Hashing", "points": 20,
            "description": "Given an array of **N** integers and a target **T**, find the **0-based indices** `i < j` of the two elements adding up to **T**. Print them separated by a space.",
            "input_format": "Line 1: `N T`\nLine 2: `N` space-separated integers.",
            "output_format": "Two integers `i j`.",
            "constraints": "`2 <= N <= 10^5`, `-10^9 <= arr[i], T <= 10^9`",
            "tests": [
                ("4 9\n2 7 11 15\n", "0 1", 1, "2 + 7 = 9.", 1),
                ("3 6\n3 2 4\n", "1 2", 1, "2 + 4 = 6.", 1),
                ("2 6\n3 3\n", "0 1", 0, "", 1),
                ("5 -8\n-1 -2 -3 -4 -5\n", "2 4", 0, "", 2),
            ],
        },
        {
            "id": "prob_valid_palindrome", "title": "Valid Palindrome Check", "slug": "valid-palindrome-check",
            "problem_type": "DSA", "difficulty": "Easy", "topic": "Strings", "points": 20,
            "description": "Determine whether string **S** is a palindrome after converting to lowercase and removing non-alphanumeric characters. Print `YES` or `NO`.",
            "input_format": "Single line string `S`.",
            "output_format": "`YES` or `NO`.",
            "constraints": "`0 <= |S| <= 2 * 10^5`",
            "tests": [
                ("A man, a plan, a canal: Panama\n", "YES", 1, "Cleaned string is a palindrome.", 1),
                ("race a car\n", "NO", 1, "Cleaned string is 'raceacar'.", 1),
                ("   \n", "YES", 0, "", 1),
                ("0P\n", "NO", 0, "", 2),
            ],
        },
        {
            "id": "prob_balanced_parens", "title": "Valid Parentheses (Stack)", "slug": "balanced-parentheses",
            "problem_type": "DSA", "difficulty": "Easy", "topic": "Stack", "points": 20,
            "description": "Given a bracket string containing `()`, `{}`, `[]`, print `VALID` if properly nested and closed, otherwise `INVALID`.",
            "input_format": "Single line bracket string `S`.",
            "output_format": "`VALID` or `INVALID`.",
            "constraints": "`1 <= |S| <= 10^5`",
            "tests": [
                ("({[]})\n", "VALID", 1, "All brackets match properly.", 1),
                ("([)]\n", "INVALID", 1, "Overlapping brackets.", 1),
                ("()[]{}\n", "VALID", 0, "", 1),
                ("]{[()]}\n", "INVALID", 0, "", 2),
            ],
        },
        {
            "id": "prob_best_time_stock", "title": "Best Time to Buy & Sell Stock", "slug": "best-time-buy-sell-stock",
            "problem_type": "DSA", "difficulty": "Easy", "topic": "Arrays & Greedy", "points": 20,
            "description": (
                "You are given an array `prices` of length **N** where `prices[i]` is the price of a given stock on day `i` (0-indexed).\n\n"
                "You want to maximize your profit by choosing a **single day** to buy one stock and choosing a **different day in the future** to sell that stock. "
                "Note that you **cannot sell a stock before you buy one** (selling index `j` must satisfy `j > i`).\n\n"
                "Print the **maximum profit** you can achieve from this single transaction. If no profit is possible (prices only fall or stay equal), print `0`.\n\n"
                "**Hint:** Track the lowest price seen so far (`min_price`) while scanning left to right. At each day `p`, check whether selling today (`p - min_price`) beats your best profit so far. This solves the problem in `O(N)` time and `O(1)` extra space."
            ),
            "input_format": "Line 1: an integer `N` — the number of days.\nLine 2: `N` space-separated integers representing `prices[0], prices[1], ..., prices[N-1]`.",
            "output_format": "Print a single integer: the maximum profit achievable from one buy-sell transaction, or `0` if no profit is possible.",
            "constraints": "`1 <= N <= 10^5`\n`0 <= prices[i] <= 10^9`",
            "tests": [
                ("6\n7 1 5 3 6 4\n", "5", 1, "Buy on day 1 (price = 1) and sell on day 4 (price = 6), so profit = 6 - 1 = 5. Buying on day 1 and selling on day 0 is not allowed because you must buy before you sell.", 1),
                ("5\n7 6 4 3 1\n", "0", 1, "Prices strictly decrease every day, so no profitable transaction can be made. Therefore the maximum profit is 0.", 1),
                ("6\n2 4 1 10 3 11\n", "10", 0, "", 2),
            ],
        },
        {
            "id": "prob_binary_search", "title": "Binary Search Target Index", "slug": "binary-search-target-index",
            "problem_type": "DSA", "difficulty": "Easy", "topic": "Binary Search", "points": 20,
            "description": "Given a sorted ascending array of **N** distinct integers and target **K**, print its 0-based index in `O(log N)` time, or `-1`.",
            "input_format": "Line 1: `N K`\nLine 2: `N` sorted integers.",
            "output_format": "Index or `-1`.",
            "constraints": "`1 <= N <= 2 * 10^5`",
            "tests": [
                ("6 9\n-1 0 3 5 9 12\n", "4", 1, "9 is at index 4.", 1),
                ("6 2\n-1 0 3 5 9 12\n", "-1", 1, "2 not found.", 1),
                ("5 -10\n-10 -5 0 5 10\n", "0", 0, "", 1),
                ("5 10\n-10 -5 0 5 10\n", "4", 0, "", 2),
            ],
        },
        # ---- DSA MEDIUM (5) ----
        {
            "id": "prob_max_subarray", "title": "Maximum Subarray Sum (Kadane)", "slug": "maximum-subarray-sum",
            "problem_type": "DSA", "difficulty": "Medium", "topic": "Dynamic Programming", "points": 30,
            "description": "Find the contiguous non-empty subarray with the largest sum using Kadane's algorithm (`O(N)`).",
            "input_format": "Line 1: `N`\nLine 2: `N` integers.",
            "output_format": "Maximum subarray sum.",
            "constraints": "`1 <= N <= 2 * 10^5`",
            "tests": [
                ("9\n-2 1 -3 4 -1 2 1 -5 4\n", "6", 1, "[4, -1, 2, 1] sums to 6.", 1),
                ("1\n-7\n", "-7", 1, "Single element.", 1),
                ("5\n-5 -2 -9 -1 -4\n", "-1", 0, "", 2),
                ("6\n10 -20 15 10 -5 12\n", "32", 0, "", 2),
            ],
        },
        {
            "id": "prob_longest_unique_substr", "title": "Longest Substring Without Repeating", "slug": "longest-unique-substring",
            "problem_type": "DSA", "difficulty": "Medium", "topic": "Sliding Window", "points": 30,
            "description": "Given string **S**, print the length of the longest substring with all unique characters.",
            "input_format": "Single line string `S`.",
            "output_format": "Maximum length integer.",
            "constraints": "`0 <= |S| <= 10^5`",
            "tests": [
                ("abcabcbb\n", "3", 1, "'abc' has length 3.", 1),
                ("bbbbb\n", "1", 1, "'b' has length 1.", 1),
                ("dvdf\n", "3", 0, "", 2),
                ("abcdefg\n", "7", 0, "", 1),
            ],
        },
        {
            "id": "prob_coin_change", "title": "Coin Change (Minimum Coins)", "slug": "coin-change-minimum",
            "problem_type": "DSA", "difficulty": "Medium", "topic": "Dynamic Programming", "points": 35,
            "description": "Compute the fewest coins required to make up `amount` (infinite supply), or print `-1` if impossible.",
            "input_format": "Line 1: `N amount`\nLine 2: `N` coin denominations.",
            "output_format": "Minimum coins or `-1`.",
            "constraints": "`1 <= N <= 100`, `0 <= amount <= 10^4`",
            "tests": [
                ("3 11\n1 2 5\n", "3", 1, "5 + 5 + 1 = 11.", 1),
                ("1 3\n2\n", "-1", 1, "Impossible.", 1),
                ("2 0\n1 5\n", "0", 0, "", 1),
                ("4 63\n1 5 10 25\n", "6", 0, "", 2),
            ],
        },
        {
            "id": "prob_number_of_islands", "title": "Number of Islands (DFS/BFS)", "slug": "number-of-islands",
            "problem_type": "DSA", "difficulty": "Medium", "topic": "Graphs", "points": 35,
            "description": "Given an `R x C` grid of `1` (land) and `0` (water), count the connected islands (4-directional).",
            "input_format": "Line 1: `R C`\nNext `R` lines: binary strings of length `C`.",
            "output_format": "Integer island count.",
            "constraints": "`1 <= R, C <= 300`",
            "tests": [
                ("4 5\n11110\n11010\n11000\n00000\n", "1", 1, "One connected island.", 1),
                ("4 5\n11000\n11000\n00100\n00011\n", "3", 1, "Three islands.", 1),
                ("3 3\n101\n010\n101\n", "5", 0, "", 2),
            ],
        },
        {
            "id": "prob_merge_intervals", "title": "Merge Overlapping Intervals", "slug": "merge-overlapping-intervals",
            "problem_type": "DSA", "difficulty": "Medium", "topic": "Sorting & Intervals", "points": 35,
            "description": "Merge all overlapping closed intervals `[start, end]` and print them sorted by start time.",
            "input_format": "Line 1: `N`\nNext `N` lines: `start end`.",
            "output_format": "Merged intervals, one per line.",
            "constraints": "`1 <= N <= 10^5`",
            "tests": [
                ("4\n1 3\n2 6\n8 10\n15 18\n", "1 6\n8 10\n15 18", 1, "[1,3] & [2,6] merge.", 1),
                ("2\n1 4\n4 5\n", "1 5", 1, "Touching intervals merge.", 1),
                ("3\n1 10\n2 3\n4 8\n", "1 10", 0, "", 2),
            ],
        },
        # ---- DSA HARD (3) ----
        {
            "id": "prob_trapping_rain_water", "title": "Trapping Rain Water", "slug": "trapping-rain-water",
            "problem_type": "DSA", "difficulty": "Hard", "topic": "Two Pointers", "points": 45,
            "description": "Given an elevation map of `N` non-negative bar heights, compute total trapped rainwater.",
            "input_format": "Line 1: `N`\nLine 2: `N` bar heights.",
            "output_format": "Total trapped units.",
            "constraints": "`1 <= N <= 10^5`",
            "tests": [
                ("12\n0 1 0 2 1 0 1 3 2 1 2 1\n", "6", 1, "6 units trapped.", 1),
                ("6\n4 2 0 3 2 5\n", "9", 1, "9 units trapped.", 1),
                ("5\n5 0 0 0 5\n", "15", 0, "", 2),
            ],
        },
        {
            "id": "prob_edit_distance", "title": "Edit Distance (Levenshtein)", "slug": "edit-distance-levenshtein",
            "problem_type": "DSA", "difficulty": "Hard", "topic": "2D Dynamic Programming", "points": 45,
            "description": "Compute minimum insert, delete, or replace operations to transform string **A** into **B**.",
            "input_format": "Line 1: `A`\nLine 2: `B`.",
            "output_format": "Minimum edits integer.",
            "constraints": "`0 <= |A|, |B| <= 1000`",
            "tests": [
                ("horse\nros\n", "3", 1, "3 operations.", 1),
                ("intention\nexecution\n", "5", 1, "5 operations.", 1),
                ("kitten\nsitting\n", "3", 0, "", 2),
            ],
        },
        {
            "id": "prob_lis", "title": "Longest Increasing Subsequence", "slug": "longest-increasing-subsequence",
            "problem_type": "DSA", "difficulty": "Hard", "topic": "DP & Binary Search", "points": 45,
            "description": "Find the length of the longest strictly increasing subsequence in `O(N log N)` time.",
            "input_format": "Line 1: `N`\nLine 2: `N` integers.",
            "output_format": "Length integer.",
            "constraints": "`1 <= N <= 10^5`",
            "tests": [
                ("8\n10 9 2 5 3 7 101 18\n", "4", 1, "[2, 3, 7, 101].", 1),
                ("6\n0 1 0 3 2 3\n", "4", 1, "[0, 1, 2, 3].", 1),
                ("6\n1 3 6 7 9 4\n", "5", 0, "", 2),
            ],
        },
        # ---- SQL (5) ----
        {
            "id": "prob_sql_high_scorers", "title": "SQL: High-Scoring CSE Students", "slug": "sql-high-scoring-cse",
            "problem_type": "SQL", "difficulty": "Easy", "topic": "SQL Filtering & Sorting", "points": 20,
            "description": "Return `name` and `score` of all **'CSE'** students with `score > 80`, ordered by `score DESC, name ASC`.",
            "input_format": "Table `Students(id, name, dept, score)`.",
            "output_format": "`name | score`.",
            "constraints": "Read-only `SELECT` query (SQLite).",
            "sql_schema": """CREATE TABLE Students (id INT PRIMARY KEY, name TEXT, dept TEXT, score INT);
INSERT INTO Students VALUES (1, 'Aarav', 'CSE', 92);
INSERT INTO Students VALUES (2, 'Priya', 'CSE', 78);
INSERT INTO Students VALUES (3, 'Rohan', 'ECE', 95);
INSERT INTO Students VALUES (4, 'Meera', 'CSE', 85);
INSERT INTO Students VALUES (5, 'Kabir', 'CSE', 92);""",
            "tests": [
                ("", "name | score\nAarav | 92\nKabir | 92\nMeera | 85", 1, "Excludes Priya (<=80) and Rohan (ECE).", 1),
                (
                    "CREATE TABLE Students (id INT PRIMARY KEY, name TEXT, dept TEXT, score INT);"
                    "INSERT INTO Students VALUES (1,'Zoya','CSE',81),(2,'Amit','CSE',80),(3,'Dev','IT',99),(4,'Ananya','CSE',81);",
                    "name | score\nAnanya | 81\nZoya | 81", 0, "", 2,
                ),
            ],
        },
        {
            "id": "prob_sql_dept_count", "title": "SQL: Departments With 2+ Students", "slug": "sql-departments-count",
            "problem_type": "SQL", "difficulty": "Easy", "topic": "SQL GROUP BY & HAVING", "points": 20,
            "description": "Return `dept` and `student_count` for departments with **at least 2 students**, ordered by `dept ASC`.",
            "input_format": "Table `Students(id, name, dept)`.",
            "output_format": "`dept | student_count`.",
            "constraints": "Use `GROUP BY` and `HAVING`.",
            "sql_schema": """CREATE TABLE Students (id INT PRIMARY KEY, name TEXT, dept TEXT);
INSERT INTO Students VALUES (1, 'Aarav', 'CSE');
INSERT INTO Students VALUES (2, 'Priya', 'CSE');
INSERT INTO Students VALUES (3, 'Rohan', 'ECE');
INSERT INTO Students VALUES (4, 'Meera', 'IT');
INSERT INTO Students VALUES (5, 'Kabir', 'IT');
INSERT INTO Students VALUES (6, 'Diya', 'CSE');""",
            "tests": [
                ("", "dept | student_count\nCSE | 3\nIT | 2", 1, "ECE has only 1 student.", 1),
                ("CREATE TABLE Students (id INT, name TEXT, dept TEXT); INSERT INTO Students VALUES (1,'A','AIML'),(2,'B','AIML'),(3,'C','ME');", "dept | student_count\nAIML | 2", 0, "", 2),
            ],
        },
        {
            "id": "prob_sql_second_salary", "title": "SQL: Second Highest Salary", "slug": "sql-second-highest-salary",
            "problem_type": "SQL", "difficulty": "Medium", "topic": "SQL Subqueries", "points": 30,
            "description": "Report the **second highest distinct salary** as `SecondHighestSalary`, or `NULL` if none exists.",
            "input_format": "Table `Employees(id, name, salary)`.",
            "output_format": "Single row `SecondHighestSalary`.",
            "constraints": "Handle duplicates and single-row tables.",
            "sql_schema": """CREATE TABLE Employees (id INT PRIMARY KEY, name TEXT, salary INT);
INSERT INTO Employees VALUES (1, 'Alice', 10000);
INSERT INTO Employees VALUES (2, 'Bob', 20000);
INSERT INTO Employees VALUES (3, 'Charlie', 20000);
INSERT INTO Employees VALUES (4, 'Diana', 30000);""",
            "tests": [
                ("", "SecondHighestSalary\n20000", 1, "Distinct: 30000, 20000, 10000.", 1),
                ("CREATE TABLE Employees (id INT, name TEXT, salary INT); INSERT INTO Employees VALUES (1,'Solo',50000);", "SecondHighestSalary\nNULL", 0, "", 2),
            ],
        },
        {
            "id": "prob_sql_missing_submissions", "title": "SQL: Students With No Submissions", "slug": "sql-missing-submissions",
            "problem_type": "SQL", "difficulty": "Medium", "topic": "SQL JOINs", "points": 30,
            "description": "Find the `name` of students who have **never submitted** any attempt, ordered by `name ASC`.",
            "input_format": "`Students(id, name)`, `Submissions(sub_id, student_id, score)`.",
            "output_format": "Column `name`.",
            "constraints": "Use `LEFT JOIN` or `NOT EXISTS`.",
            "sql_schema": """CREATE TABLE Students (id INT PRIMARY KEY, name TEXT);
CREATE TABLE Submissions (sub_id INT PRIMARY KEY, student_id INT, score INT);
INSERT INTO Students VALUES (1, 'Aarav');
INSERT INTO Students VALUES (2, 'Priya');
INSERT INTO Students VALUES (3, 'Rohan');
INSERT INTO Students VALUES (4, 'Zara');
INSERT INTO Submissions VALUES (101, 1, 90);
INSERT INTO Submissions VALUES (102, 3, 75);""",
            "tests": [
                ("", "name\nPriya\nZara", 1, "Priya and Zara have no submissions.", 1),
                ("CREATE TABLE Students (id INT, name TEXT); CREATE TABLE Submissions (sub_id INT, student_id INT, score INT); INSERT INTO Students VALUES (1,'Karan'),(2,'Neha'); INSERT INTO Submissions VALUES (1,1,50);", "name\nNeha", 0, "", 2),
            ],
        },
        {
            "id": "prob_sql_dept_top_earner", "title": "SQL: Top Earner Per Department", "slug": "sql-dept-top-earner",
            "problem_type": "SQL", "difficulty": "Hard", "topic": "SQL Window Functions", "points": 40,
            "description": "Find employee(s) earning the **highest salary in each department** (include ties). Order by `dept ASC, name ASC`.",
            "input_format": "`Department(id, dept)`, `Employee(id, name, salary, dept_id)`.",
            "output_format": "`dept | name | salary`.",
            "constraints": "Use `DENSE_RANK()` or correlated subquery.",
            "sql_schema": """CREATE TABLE Department (id INT PRIMARY KEY, dept TEXT);
CREATE TABLE Employee (id INT PRIMARY KEY, name TEXT, salary INT, dept_id INT);
INSERT INTO Department VALUES (1, 'Engineering');
INSERT INTO Department VALUES (2, 'Data');
INSERT INTO Employee VALUES (1, 'Aarav', 95000, 1);
INSERT INTO Employee VALUES (2, 'Priya', 95000, 1);
INSERT INTO Employee VALUES (3, 'Rohan', 80000, 1);
INSERT INTO Employee VALUES (4, 'Meera', 88000, 2);
INSERT INTO Employee VALUES (5, 'Kabir', 72000, 2);""",
            "tests": [
                ("", "dept | name | salary\nData | Meera | 88000\nEngineering | Aarav | 95000\nEngineering | Priya | 95000", 1, "Includes both tied top earners in Engineering.", 1),
                ("CREATE TABLE Department (id INT, dept TEXT); CREATE TABLE Employee (id INT, name TEXT, salary INT, dept_id INT); INSERT INTO Department VALUES (10,'AI'),(20,'Security'); INSERT INTO Employee VALUES (1,'Vikram',120000,10),(2,'Sana',110000,10),(3,'Dev',105000,20);", "dept | name | salary\nAI | Vikram | 120000\nSecurity | Dev | 105000", 0, "", 2),
            ],
        },
        # ==================== 24 NEW PRACTICE ARENA PROBLEMS ====================
        # ---- NEW DSA EASY (8) ----
        {
            "id": "prob_reverse_words", "title": "Reverse Words in a Sentence", "slug": "reverse-words-sentence",
            "problem_type": "DSA", "difficulty": "Easy", "topic": "Strings", "points": 15,
            "description": "Given a sentence **S**, reverse the order of the words and print them separated by a single space (trim extra spaces).",
            "input_format": "Single line string `S`.",
            "output_format": "Reversed words joined by one space.",
            "constraints": "`1 <= |S| <= 10^5`",
            "tests": [
                ("the sky is blue\n", "blue is sky the", 1, "Words reversed.", 1),
                ("  hello   college world  \n", "world college hello", 1, "Extra spaces removed.", 1),
                ("coding\n", "coding", 0, "", 1),
                ("a b c d\n", "d c b a", 0, "", 2),
            ],
        },
        {
            "id": "prob_count_vowels", "title": "Count Vowels & Consonants", "slug": "count-vowels-consonants",
            "problem_type": "DSA", "difficulty": "Easy", "topic": "Strings", "points": 15,
            "description": "Given a string **S**, count the number of English **vowels** (`a,e,i,o,u`, case-insensitive) and **consonants** (ignore spaces, digits, and punctuation). Print `vowels consonants`.",
            "input_format": "Single line string `S`.",
            "output_format": "Two integers: `vowels consonants`.",
            "constraints": "`1 <= |S| <= 10^5`",
            "tests": [
                ("CampusRank\n", "3 7", 1, "Vowels: a,u,a (3); Consonants: 7.", 1),
                ("Hello World 123!\n", "3 7", 1, "Ignores spaces, digits, punctuation.", 1),
                ("AEIOU\n", "5 0", 0, "", 1),
                ("bcdfg\n", "0 5", 0, "", 2),
            ],
        },
        {
            "id": "prob_valid_anagram", "title": "Valid Anagram Check", "slug": "valid-anagram-check",
            "problem_type": "DSA", "difficulty": "Easy", "topic": "Strings & Hashing", "points": 15,
            "description": "Given two lowercase strings **A** and **B**, print `YES` if **B** is an anagram of **A**, otherwise print `NO`.",
            "input_format": "Line 1: string `A`\nLine 2: string `B`.",
            "output_format": "`YES` or `NO`.",
            "constraints": "`1 <= |A|, |B| <= 10^5`",
            "tests": [
                ("anagram\nnagaram\n", "YES", 1, "Same character frequencies.", 1),
                ("rat\ncar\n", "NO", 1, "Different characters.", 1),
                ("listen\nsilent\n", "YES", 0, "", 1),
                ("aabb\nabbb\n", "NO", 0, "", 2),
            ],
        },
        {
            "id": "prob_move_zeroes", "title": "Move Zeroes to End", "slug": "move-zeroes-to-end",
            "problem_type": "DSA", "difficulty": "Easy", "topic": "Two Pointers", "points": 20,
            "description": "Given an integer array of length **N**, move all `0`s to the end while maintaining the relative order of non-zero elements.",
            "input_format": "Line 1: `N`\nLine 2: `N` space-separated integers.",
            "output_format": "Modified array on one line.",
            "constraints": "`1 <= N <= 10^5`",
            "tests": [
                ("5\n0 1 0 3 12\n", "1 3 12 0 0", 1, "Zeroes shifted right.", 1),
                ("1\n0\n", "0", 1, "Single zero.", 1),
                ("6\n4 0 5 0 0 2\n", "4 5 2 0 0 0", 0, "", 2),
            ],
        },
        {
            "id": "prob_majority_element", "title": "Majority Element (Boyer-Moore)", "slug": "majority-element",
            "problem_type": "DSA", "difficulty": "Easy", "topic": "Arrays & Hashing", "points": 20,
            "description": "Given an array of **N** integers where one element appears strictly more than `N/2` times, print that majority element in `O(N)` time and `O(1)` space.",
            "input_format": "Line 1: `N`\nLine 2: `N` integers.",
            "output_format": "Majority element integer.",
            "constraints": "`1 <= N <= 10^5`",
            "tests": [
                ("3\n3 2 3\n", "3", 1, "3 appears twice.", 1),
                ("7\n2 2 1 1 1 2 2\n", "2", 1, "2 appears 4/7 times.", 1),
                ("5\n9 9 9 1 2\n", "9", 0, "", 2),
            ],
        },
        {
            "id": "prob_remove_duplicates", "title": "Remove Duplicates (Sorted Array)", "slug": "remove-duplicates-sorted",
            "problem_type": "DSA", "difficulty": "Easy", "topic": "Two Pointers", "points": 15,
            "description": "Given a **sorted** integer array of length **N**, print the unique elements in ascending order separated by spaces.",
            "input_format": "Line 1: `N`\nLine 2: `N` sorted integers.",
            "output_format": "Unique elements separated by spaces.",
            "constraints": "`1 <= N <= 10^5`",
            "tests": [
                ("3\n1 1 2\n", "1 2", 1, "Duplicate 1 removed.", 1),
                ("10\n0 0 1 1 1 2 2 3 3 4\n", "0 1 2 3 4", 1, "Five unique values.", 1),
                ("4\n5 5 5 5\n", "5", 0, "", 2),
            ],
        },
        {
            "id": "prob_fibonacci_dp", "title": "Fibonacci Number (Iterative/DP)", "slug": "fibonacci-number-dp",
            "problem_type": "DSA", "difficulty": "Easy", "topic": "Dynamic Programming", "points": 15,
            "description": "Given integer **N**, compute the **N-th** Fibonacci number where `F(0)=0, F(1)=1, F(n)=F(n-1)+F(n-2)`.",
            "input_format": "Single integer `N`.",
            "output_format": "Single integer `F(N)`.",
            "constraints": "`0 <= N <= 70`",
            "tests": [
                ("2\n", "1", 1, "F(2) = 1.", 1),
                ("6\n", "8", 1, "0,1,1,2,3,5,8.", 1),
                ("0\n", "0", 0, "", 1),
                ("10\n", "55", 0, "", 2),
            ],
        },
        {
            "id": "prob_climbing_stairs", "title": "Climbing Stairs Ways", "slug": "climbing-stairs-ways",
            "problem_type": "DSA", "difficulty": "Easy", "topic": "Dynamic Programming", "points": 20,
            "description": "You are climbing a staircase of **N** steps. Each move you can climb `1` or `2` steps. Print how many distinct ways you can reach the top.",
            "input_format": "Single integer `N`.",
            "output_format": "Number of distinct ways.",
            "constraints": "`1 <= N <= 60`",
            "tests": [
                ("2\n", "2", 1, "1+1 or 2.", 1),
                ("3\n", "3", 1, "1+1+1, 1+2, 2+1.", 1),
                ("5\n", "8", 0, "", 1),
                ("10\n", "89", 0, "", 2),
            ],
        },
        # ---- NEW DSA MEDIUM (6) ----
        {
            "id": "prob_max_product_subarray", "title": "Maximum Product Subarray", "slug": "max-product-subarray",
            "problem_type": "DSA", "difficulty": "Medium", "topic": "Dynamic Programming", "points": 30,
            "description": "Given an integer array of length **N**, find the contiguous non-empty subarray that has the **largest product**.",
            "input_format": "Line 1: `N`\nLine 2: `N` integers.",
            "output_format": "Maximum product integer.",
            "constraints": "`1 <= N <= 10^5`",
            "tests": [
                ("4\n2 3 -2 4\n", "6", 1, "[2, 3] has product 6.", 1),
                ("3\n-2 0 -1\n", "0", 1, "Subarray [0] gives 0.", 1),
                ("4\n-2 3 -4 2\n", "48", 0, "", 2),
            ],
        },
        {
            "id": "prob_rotate_array", "title": "Rotate Array Right by K Steps", "slug": "rotate-array-k-steps",
            "problem_type": "DSA", "difficulty": "Medium", "topic": "Arrays", "points": 25,
            "description": "Rotate an array of **N** integers to the **right** by **K** steps (in-place reversal works in `O(N)` time, `O(1)` space).",
            "input_format": "Line 1: `N K`\nLine 2: `N` integers.",
            "output_format": "Rotated array on one line.",
            "constraints": "`1 <= N <= 10^5`, `0 <= K <= 10^9`",
            "tests": [
                ("7 3\n1 2 3 4 5 6 7\n", "5 6 7 1 2 3 4", 1, "Last 3 elements move to front.", 1),
                ("4 2\n-1 -100 3 99\n", "3 99 -1 -100", 1, "Shifted right by 2.", 1),
                ("3 7\n1 2 3\n", "3 1 2", 0, "", 2),
            ],
        },
        {
            "id": "prob_group_anagrams_count", "title": "Group Anagrams Count", "slug": "group-anagrams-count",
            "problem_type": "DSA", "difficulty": "Medium", "topic": "Strings & Hashing", "points": 30,
            "description": "Given **N** lowercase words, group anagrams together and print the **number of distinct anagram groups**.",
            "input_format": "Line 1: `N`\nLine 2: `N` space-separated words.",
            "output_format": "Single integer: number of groups.",
            "constraints": "`1 <= N <= 10^4`",
            "tests": [
                ("6\neat tea tan ate nat bat\n", "3", 1, "[eat,tea,ate], [tan,nat], [bat].", 1),
                ("3\nabc bca cab\n", "1", 1, "All are anagrams.", 1),
                ("4\ndog cat bird fish\n", "4", 0, "", 2),
            ],
        },
        {
            "id": "prob_subarray_sum_k", "title": "Subarray Sum Equals K", "slug": "subarray-sum-equals-k",
            "problem_type": "DSA", "difficulty": "Medium", "topic": "Prefix Sum & Hashing", "points": 35,
            "description": "Given an integer array of length **N** (may contain negatives) and integer **K**, count the total number of contiguous subarrays whose sum equals **K**.",
            "input_format": "Line 1: `N K`\nLine 2: `N` integers.",
            "output_format": "Integer count of subarrays.",
            "constraints": "`1 <= N <= 10^5`",
            "tests": [
                ("3 2\n1 1 1\n", "2", 1, "[1,1] at (0,1) and (1,2).", 1),
                ("3 3\n1 2 3\n", "2", 1, "[1,2] and [3].", 1),
                ("5 0\n1 -1 2 -2 0\n", "6", 0, "", 2),
            ],
        },
        {
            "id": "prob_search_rotated", "title": "Search in Rotated Sorted Array", "slug": "search-rotated-sorted",
            "problem_type": "DSA", "difficulty": "Medium", "topic": "Binary Search", "points": 30,
            "description": "A sorted array of distinct integers was rotated at an unknown pivot. Find target **K**'s 0-based index in `O(log N)` time, or print `-1`.",
            "input_format": "Line 1: `N K`\nLine 2: `N` integers.",
            "output_format": "Index or `-1`.",
            "constraints": "`1 <= N <= 10^5`",
            "tests": [
                ("7 0\n4 5 6 7 0 1 2\n", "4", 1, "0 is at index 4.", 1),
                ("7 3\n4 5 6 7 0 1 2\n", "-1", 1, "3 not present.", 1),
                ("5 5\n3 4 5 1 2\n", "2", 0, "", 2),
            ],
        },
        {
            "id": "prob_kth_largest", "title": "Kth Largest Element in Array", "slug": "kth-largest-element",
            "problem_type": "DSA", "difficulty": "Medium", "topic": "Sorting & Heaps", "points": 25,
            "description": "Given an integer array of length **N** and an integer **K**, print the **K-th largest** element in sorted order (duplicates count).",
            "input_format": "Line 1: `N K`\nLine 2: `N` integers.",
            "output_format": "The K-th largest integer.",
            "constraints": "`1 <= K <= N <= 10^5`",
            "tests": [
                ("6 2\n3 2 1 5 6 4\n", "5", 1, "Sorted desc: 6, 5, 4, ...", 1),
                ("9 4\n3 2 3 1 2 4 5 5 6\n", "4", 1, "4th largest is 4.", 1),
                ("5 1\n-10 -2 -5 -1 -9\n", "-1", 0, "", 2),
            ],
        },
        # ---- NEW DSA HARD (3) ----
        {
            "id": "prob_sliding_window_max", "title": "Sliding Window Maximum", "slug": "sliding-window-maximum",
            "problem_type": "DSA", "difficulty": "Hard", "topic": "Sliding Window & Deque", "points": 45,
            "description": "Given an array of **N** integers and window size **K**, print the maximum element in each contiguous window of size **K** as it slides left to right.",
            "input_format": "Line 1: `N K`\nLine 2: `N` integers.",
            "output_format": "Space-separated window maximums.",
            "constraints": "`1 <= K <= N <= 10^5`",
            "tests": [
                ("8 3\n1 3 -1 -3 5 3 6 7\n", "3 3 5 5 6 7", 1, "6 windows of size 3.", 1),
                ("1 1\n42\n", "42", 1, "Single element.", 1),
                ("5 2\n9 7 5 3 1\n", "9 7 5 3", 0, "", 2),
            ],
        },
        {
            "id": "prob_longest_valid_parens", "title": "Longest Valid Parentheses", "slug": "longest-valid-parentheses",
            "problem_type": "DSA", "difficulty": "Hard", "topic": "Stack & DP", "points": 45,
            "description": "Given a string containing only `(` and `)`, find the length of the **longest valid (well-formed)** parentheses substring.",
            "input_format": "Single line string `S`.",
            "output_format": "Single integer length.",
            "constraints": "`0 <= |S| <= 10^5`",
            "tests": [
                ("(()\n", "2", 1, "'()' has length 2.", 1),
                (")()())\n", "4", 1, "'()()' has length 4.", 1),
                ("((()))()\n", "8", 0, "", 2),
            ],
        },
        {
            "id": "prob_min_path_sum", "title": "Minimum Path Sum in Grid", "slug": "min-path-sum-grid",
            "problem_type": "DSA", "difficulty": "Hard", "topic": "2D Dynamic Programming", "points": 40,
            "description": "Given an **R × C** grid of non-negative integers, find a path from top-left `(0,0)` to bottom-right `(R-1,C-1)` moving only **right** or **down** that minimizes the sum of numbers along the path.",
            "input_format": "Line 1: `R C`\nNext `R` lines: `C` integers each.",
            "output_format": "Single integer minimum path sum.",
            "constraints": "`1 <= R, C <= 200`",
            "tests": [
                ("3 3\n1 3 1\n1 5 1\n4 2 1\n", "7", 1, "1 -> 3 -> 1 -> 1 -> 1 = 7.", 1),
                ("2 3\n1 2 3\n4 5 6\n", "12", 1, "1 -> 2 -> 3 -> 6 = 12.", 1),
                ("1 3\n5 2 4\n", "11", 0, "", 2),
            ],
        },
        # ---- NEW SQL (7) ----
        {
            "id": "prob_sql_city_salary", "title": "SQL: Filter Employees by City & Salary", "slug": "sql-city-salary",
            "problem_type": "SQL", "difficulty": "Easy", "topic": "SQL Filtering & Sorting", "points": 15,
            "description": "Select `name` and `salary` of employees living in `'Delhi'` with `salary >= 50000`, ordered by `salary DESC`.",
            "input_format": "`Employees(id, name, city, salary)`.",
            "output_format": "`name | salary`.",
            "constraints": "Read-only `SELECT` query.",
            "sql_schema": """CREATE TABLE Employees (id INT PRIMARY KEY, name TEXT, city TEXT, salary INT);
INSERT INTO Employees VALUES (1, 'Asha', 'Delhi', 65000);
INSERT INTO Employees VALUES (2, 'Raju', 'Mumbai', 75000);
INSERT INTO Employees VALUES (3, 'Kiran', 'Delhi', 48000);
INSERT INTO Employees VALUES (4, 'Meena', 'Delhi', 80000);""",
            "tests": [
                ("", "name | salary\nMeena | 80000\nAsha | 65000", 1, "Excludes Mumbai & salary < 50000.", 1),
                ("CREATE TABLE Employees (id INT, name TEXT, city TEXT, salary INT); INSERT INTO Employees VALUES (1,'Dev','Delhi',50000),(2,'Sia','Pune',90000);", "name | salary\nDev | 50000", 0, "", 2),
            ],
        },
        {
            "id": "prob_sql_avg_dept", "title": "SQL: Average Score Per Department", "slug": "sql-avg-score-dept",
            "problem_type": "SQL", "difficulty": "Easy", "topic": "SQL GROUP BY", "points": 20,
            "description": "Return each `dept` and its average score rounded to 1 decimal place as `avg_score`, ordered by `dept ASC`.",
            "input_format": "`Results(id, dept, score)`.",
            "output_format": "`dept | avg_score`.",
            "constraints": "Use `ROUND(AVG(score), 1)`.",
            "sql_schema": """CREATE TABLE Results (id INT PRIMARY KEY, dept TEXT, score INT);
INSERT INTO Results VALUES (1, 'CSE', 80);
INSERT INTO Results VALUES (2, 'CSE', 90);
INSERT INTO Results VALUES (3, 'IT', 70);
INSERT INTO Results VALUES (4, 'IT', 75);""",
            "tests": [
                ("", "dept | avg_score\nCSE | 85.0\nIT | 72.5", 1, "Average per department.", 1),
                ("CREATE TABLE Results (id INT, dept TEXT, score INT); INSERT INTO Results VALUES (1,'ECE',60),(2,'ECE',90);", "dept | avg_score\nECE | 75.0", 0, "", 2),
            ],
        },
        {
            "id": "prob_sql_dup_emails", "title": "SQL: Find Duplicate Emails", "slug": "sql-duplicate-emails",
            "problem_type": "SQL", "difficulty": "Easy", "topic": "SQL GROUP BY", "points": 20,
            "description": "Write a SQL query to report all duplicate `email` values in the `Users` table, ordered by `email ASC`.",
            "input_format": "`Users(id, email)`.",
            "output_format": "Column `email`.",
            "constraints": "Use `GROUP BY` and `HAVING COUNT(*) > 1`.",
            "sql_schema": """CREATE TABLE Users (id INT PRIMARY KEY, email TEXT);
INSERT INTO Users VALUES (1, 'a@college.edu');
INSERT INTO Users VALUES (2, 'b@college.edu');
INSERT INTO Users VALUES (3, 'a@college.edu');
INSERT INTO Users VALUES (4, 'c@college.edu');
INSERT INTO Users VALUES (5, 'c@college.edu');""",
            "tests": [
                ("", "email\na@college.edu\nc@college.edu", 1, "a@ and c@ appear twice.", 1),
                ("CREATE TABLE Users (id INT, email TEXT); INSERT INTO Users VALUES (1,'x@y.com'),(2,'x@y.com'),(3,'z@y.com');", "email\nx@y.com", 0, "", 2),
            ],
        },
        {
            "id": "prob_sql_earn_more_mgr", "title": "SQL: Employees Earning More Than Manager", "slug": "sql-earn-more-manager",
            "problem_type": "SQL", "difficulty": "Medium", "topic": "SQL JOINs", "points": 30,
            "description": "Find the `name` of employees who earn strictly **more than their manager**, ordered by `name ASC`.",
            "input_format": "`Employee(id, name, salary, manager_id)`.",
            "output_format": "Column `name`.",
            "constraints": "Use a Self `JOIN`.",
            "sql_schema": """CREATE TABLE Employee (id INT PRIMARY KEY, name TEXT, salary INT, manager_id INT);
INSERT INTO Employee VALUES (1, 'Joe', 70000, 3);
INSERT INTO Employee VALUES (2, 'Henry', 80000, 4);
INSERT INTO Employee VALUES (3, 'Sam', 60000, NULL);
INSERT INTO Employee VALUES (4, 'Max', 90000, NULL);""",
            "tests": [
                ("", "name\nJoe", 1, "Joe (70k) > Sam (60k).", 1),
                ("CREATE TABLE Employee (id INT, name TEXT, salary INT, manager_id INT); INSERT INTO Employee VALUES (1,'Boss',50,NULL),(2,'Dev',80,1),(3,'QA',40,1);", "name\nDev", 0, "", 2),
            ],
        },
        {
            "id": "prob_sql_running_total", "title": "SQL: Running Total of Exam Scores", "slug": "sql-running-total",
            "problem_type": "SQL", "difficulty": "Medium", "topic": "SQL Window Functions", "points": 30,
            "description": "Calculate the cumulative running total of `score` ordered by `exam_date ASC` as `running_total`.",
            "input_format": "`Scores(exam_date, score)`.",
            "output_format": "`exam_date | score | running_total`.",
            "constraints": "Use `SUM(score) OVER (ORDER BY exam_date)`.",
            "sql_schema": """CREATE TABLE Scores (exam_date TEXT PRIMARY KEY, score INT);
INSERT INTO Scores VALUES ('2026-01-01', 20);
INSERT INTO Scores VALUES ('2026-01-02', 30);
INSERT INTO Scores VALUES ('2026-01-03', 25);""",
            "tests": [
                ("", "exam_date | score | running_total\n2026-01-01 | 20 | 20\n2026-01-02 | 30 | 50\n2026-01-03 | 25 | 75", 1, "Cumulative sum.", 1),
                ("CREATE TABLE Scores (exam_date TEXT, score INT); INSERT INTO Scores VALUES ('2026-02-01',10),('2026-02-02',40);", "exam_date | score | running_total\n2026-02-01 | 10 | 10\n2026-02-02 | 40 | 50", 0, "", 2),
            ],
        },
        {
            "id": "prob_sql_never_ordered", "title": "SQL: Customers Who Never Ordered", "slug": "sql-customers-never-ordered",
            "problem_type": "SQL", "difficulty": "Medium", "topic": "SQL JOINs", "points": 25,
            "description": "Return the `name` of customers who have placed **zero orders**, ordered by `name ASC`.",
            "input_format": "`Customers(id, name)`, `Orders(id, customer_id)`.",
            "output_format": "Column `name`.",
            "constraints": "Use `LEFT JOIN ... WHERE o.id IS NULL`.",
            "sql_schema": """CREATE TABLE Customers (id INT PRIMARY KEY, name TEXT);
CREATE TABLE Orders (id INT PRIMARY KEY, customer_id INT);
INSERT INTO Customers VALUES (1, 'Alice');
INSERT INTO Customers VALUES (2, 'Bob');
INSERT INTO Customers VALUES (3, 'Charlie');
INSERT INTO Orders VALUES (10, 1);""",
            "tests": [
                ("", "name\nBob\nCharlie", 1, "Only Alice ordered.", 1),
                ("CREATE TABLE Customers (id INT, name TEXT); CREATE TABLE Orders (id INT, customer_id INT); INSERT INTO Customers VALUES (1,'X'),(2,'Y'); INSERT INTO Orders VALUES (1,2);", "name\nX", 0, "", 2),
            ],
        },
        {
            "id": "prob_sql_rank_dept", "title": "SQL: Rank Students Within Each Dept", "slug": "sql-rank-students-dept",
            "problem_type": "SQL", "difficulty": "Hard", "topic": "SQL Window Functions", "points": 40,
            "description": "Rank students within each `dept` by `score DESC` using `DENSE_RANK()` as `dept_rank`. Return `dept, name, score, dept_rank` ordered by `dept ASC, dept_rank ASC, name ASC`.",
            "input_format": "`Students(id, name, dept, score)`.",
            "output_format": "`dept | name | score | dept_rank`.",
            "constraints": "Use `DENSE_RANK() OVER (PARTITION BY dept ORDER BY score DESC)`.",
            "sql_schema": """CREATE TABLE Students (id INT PRIMARY KEY, name TEXT, dept TEXT, score INT);
INSERT INTO Students VALUES (1, 'Aarav', 'CSE', 95);
INSERT INTO Students VALUES (2, 'Priya', 'CSE', 95);
INSERT INTO Students VALUES (3, 'Kabir', 'CSE', 80);
INSERT INTO Students VALUES (4, 'Meera', 'IT', 88);
INSERT INTO Students VALUES (5, 'Dev', 'IT', 72);""",
            "tests": [
                ("", "dept | name | score | dept_rank\nCSE | Aarav | 95 | 1\nCSE | Priya | 95 | 1\nCSE | Kabir | 80 | 2\nIT | Meera | 88 | 1\nIT | Dev | 72 | 2", 1, "Ties share rank 1; next is rank 2.", 1),
                ("CREATE TABLE Students (id INT, name TEXT, dept TEXT, score INT); INSERT INTO Students VALUES (1,'A','ECE',90),(2,'B','ECE',70);", "dept | name | score | dept_rank\nECE | A | 90 | 1\nECE | B | 70 | 2", 0, "", 2),
            ],
        },
    ]


def seed_database() -> None:
    db = get_db()
    ts = now_iso()
    fac_id = "usr_faculty_01"

    if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        db.executemany(
            """INSERT OR IGNORE INTO users (id, name, email, password_hash, role, roll_no, mobile, department, semester, account_status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVE', ?)""",
            [
                ("usr_admin_01", "Master Administrator", "avitcse@avit.ac.in", hash_password("AvitCse@123"), "ADMIN", "ADMIN-01", "9800000000", "ADMIN", "-", ts),
                (fac_id, "Dr. Rajesh Sharma", "faculty@college.edu", hash_password("Admin@123"), "FACULTY", "FAC-CSE-01", "9800000001", "CSE", "-", ts),
                ("usr_student_01", "Aarav Verma", "student@college.edu", hash_password("Student@123"), "STUDENT", "REG2026001", "9800000011", "CSE", "4", ts),
                ("usr_student_02", "Priya Patel", "priya@college.edu", hash_password("Student@123"), "STUDENT", "REG2026002", "9800000012", "CSE", "4", ts),
                ("usr_student_03", "Rohan Gupta", "rohan@college.edu", hash_password("Student@123"), "STUDENT", "REG2026003", "9800000013", "IT", "4", ts),
            ],
        )
    elif not db.execute("SELECT id FROM users WHERE role='ADMIN'").fetchone():
        db.execute(
            """INSERT INTO users (id, name, email, password_hash, role, roll_no, mobile, department, semester, account_status, created_at)
               VALUES (?, ?, ?, ?, 'ADMIN', 'ADMIN-01', '9800000000', 'ADMIN', '-', 'ACTIVE', ?)""",
            ("usr_admin_01", "Master Administrator", "avitcse@avit.ac.in", hash_password("AvitCse@123"), ts),
        )
    else:
        # Ensure default seeded admin uses updated email & password
        db.execute(
            "UPDATE users SET email=?, password_hash=? WHERE id='usr_admin_01' AND role='ADMIN'",
            ("avitcse@avit.ac.in", hash_password("AvitCse@123")),
        )

    for p in _curated_problems() + get_extra_problems():
        exists = db.execute("SELECT id FROM problems WHERE id = ?", (p["id"],)).fetchone()
        if not exists:
            starter = auto_generate_starter(p["problem_type"], p["title"], p["topic"], p.get("sql_schema", ""))
            db.execute(
                """INSERT INTO problems (
                    id, title, slug, problem_type, difficulty, topic, points, time_limit_ms,
                    description, input_format, output_format, constraints, sql_schema,
                    starter_code_json, is_practice_visible, created_by, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 4000, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)""",
                (
                    p["id"], p["title"], p["slug"], p["problem_type"], p["difficulty"],
                    p["topic"], p["points"], p["description"], p["input_format"],
                    p["output_format"], p["constraints"], p.get("sql_schema", ""),
                    json.dumps(starter), fac_id, ts, ts,
                ),
            )
            for idx, (inp, exp, is_s, expl, w) in enumerate(p["tests"]):
                db.execute(
                    """INSERT INTO test_cases (id, problem_id, input, expected_output, is_sample, explanation, weight, sort_order)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (new_id("tc"), p["id"], inp, exp, is_s, expl, w, idx),
                )
        elif p["id"] == "prob_best_time_stock":
            # Upgrade existing Best Time to Buy & Sell Stock metadata + sample explanations without touching submissions
            db.execute(
                """UPDATE problems
                   SET description = ?, input_format = ?, output_format = ?, constraints = ?, updated_at = ?
                   WHERE id = ?""",
                (p["description"], p["input_format"], p["output_format"], p["constraints"], ts, p["id"]),
            )
            for idx, (inp, exp, is_s, expl, w) in enumerate(p["tests"]):
                if is_s and expl:
                    db.execute(
                        "UPDATE test_cases SET explanation = ? WHERE problem_id = ? AND sort_order = ? AND is_sample = 1",
                        (expl, p["id"], idx),
                    )
        # Refresh starter_code_json to comment-only guidance for existing seeded problems
        starter = auto_generate_starter(p["problem_type"], p["title"], p["topic"], p.get("sql_schema", ""))
        db.execute("UPDATE problems SET starter_code_json = ? WHERE id = ?", (json.dumps(starter), p["id"]))

    if db.execute("SELECT COUNT(*) FROM exams").fetchone()[0] == 0:
        # 1. Live exam (2 warnings -> lock on 3rd)
        ex1 = "exam_dsa_mid_2026"
        db.execute(
            """INSERT INTO exams (
                id, title, description, instructions, duration_minutes, start_at, end_at, status,
                allowed_languages_json, proctoring_enabled, max_violations, require_fullscreen,
                require_camera, require_mic, block_copy_paste, block_devtools, show_leaderboard,
                show_results, created_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 60, NULL, NULL, 'PUBLISHED', ?, 1, 3, 1, 1, 1, 1, 1, 0, 1, ?, ?, ?)""",
            (
                ex1,
                "Mid-Semester DSA + SQL Lab Exam",
                "Python, Java & SQL assessment with Camera/Mic monitoring. 2 warnings allowed; locked on 3rd violation.",
                "1. Stay inside fullscreen mode.\n2. You receive 2 warnings for tab switch or fullscreen exit; 3rd violation locks & auto-submits.\n3. Keep Camera & Microphone active.",
                json.dumps(["python", "java", "sql"]), fac_id, ts, ts,
            ),
        )
        for i, pid in enumerate(["prob_two_sum", "prob_max_subarray", "prob_sql_high_scorers"]):
            db.execute("INSERT INTO exam_problems VALUES (?, ?, NULL, ?)", (ex1, pid, i))

        # 2. Scheduled upcoming exam (starts in 2 hours)
        ex2 = "exam_sql_sched"
        start_future = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat().replace("+00:00", "Z")
        end_future = (datetime.now(timezone.utc) + timedelta(hours=4)).isoformat().replace("+00:00", "Z")
        db.execute(
            """INSERT INTO exams (
                id, title, description, instructions, duration_minutes, start_at, end_at, status,
                allowed_languages_json, proctoring_enabled, max_violations, require_fullscreen,
                require_camera, require_mic, block_copy_paste, block_devtools, show_leaderboard,
                show_results, created_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 45, ?, ?, 'PUBLISHED', ?, 1, 3, 1, 1, 1, 1, 1, 1, 1, ?, ?, ?)""",
            (
                ex2,
                "DBMS SQL Practical (Scheduled)",
                "Upcoming scheduled SQL assessment covering SELECT, subqueries, and window functions.",
                "Starts automatically at the scheduled time.",
                start_future, end_future, json.dumps(["sql"]), fac_id, ts, ts,
            ),
        )
        for i, pid in enumerate(["prob_sql_high_scorers", "prob_sql_second_salary", "prob_sql_dept_top_earner"]):
            db.execute("INSERT INTO exam_problems VALUES (?, ?, NULL, ?)", (ex2, pid, i))

        # 3. Open practice contest
        ex3 = "exam_open_prac"
        db.execute(
            """INSERT INTO exams (
                id, title, description, instructions, duration_minutes, start_at, end_at, status,
                allowed_languages_json, proctoring_enabled, max_violations, require_fullscreen,
                require_camera, require_mic, block_copy_paste, block_devtools, show_leaderboard,
                show_results, created_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 90, NULL, NULL, 'PUBLISHED', ?, 0, 99, 0, 0, 0, 0, 0, 1, 1, ?, ?, ?)""",
            (
                ex3,
                "Python, Java & SQL Open Contest",
                "Unproctored practice contest with live leaderboard.",
                "Practice mode — no camera, mic, or tab-switch lock.",
                json.dumps(["python", "java", "sql"]), fac_id, ts, ts,
            ),
        )
        for i, pid in enumerate(["prob_two_sum", "prob_best_time_stock", "prob_coin_change", "prob_sql_missing_submissions"]):
            db.execute("INSERT INTO exam_problems VALUES (?, ?, NULL, ?)", (ex3, pid, i))

    db.commit()
