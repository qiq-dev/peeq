# peeq

SQL for CSV, JSON, and Parquet files: on the command line, or as a library in your own [qiq](https://qiq-lang.com/) programs. It's one 4 MB program that needs nothing else installed, no database, and no import step.

```sh
peeq "select country, count(*) as users, avg(age) from users.csv group by country order by users desc"
```

```text
country  users  avg(age)
───────  ─────  ────────
GB         412      36.2
US         388      41.7
```

```sh
peeq users.csv                                    # its columns, and the first rows
peeq "select * from users.csv where age > 30" -o adults.json
peeq events.jsonl.gz -o events.parquet            # convert a whole file
curl -s https://example.com/data.json | peeq "select id, user.name from - limit 5"
```

## Install

Download the program for Linux on x86-64:

```sh
curl -fLo peeq https://github.com/qiq-dev/peeq/releases/download/v0.5.0/peeq-0.5.0-x86_64-linux
chmod +x peeq
sudo mv peeq /usr/local/bin/
```

On arm64, such as AWS Graviton or a 64-bit Raspberry Pi, download `peeq-0.5.0-aarch64-linux` instead. All versions, with their checksums, are on the [releases page](https://github.com/qiq-dev/peeq/releases).

It's a single static executable, so you can also copy it to any other Linux machine of the same architecture.

To build it yourself, with [qiq](https://qiq-lang.com/) 1.3 or later:

```sh
qiq build main.qiq -o peeq
```

## Files

peeq reads CSV, TSV, JSON (an array of objects), and JSON Lines, gzipped or not, and Parquet. It goes by the file's name, or by its contents if the name doesn't say. `-` is standard input. Quote a name that has spaces: `from 'my file.csv'`.

**CSV.** The first line is the columns' names, unless you say `--no-header`. The delimiter is guessed from `,`, tab, `;`, and `|`. An empty field is null. Text that isn't UTF-8 is read as Latin-1.

**Types** come from the values. A CSV column is `int`, `double`, or `bool` only if every value read is one; otherwise it's `text`. So `00123` and `+44` stay as they are, and a column of them is text: compare it with `'00123'`. Dates are text, which sorts and compares correctly when they're written `2026-12-31`.

**Arrays inside JSON.** If the rows are in an array inside an object, name it after the file: `from data.json:users`, or `from data.json:result.users` for one that's further in. `peeq data.json` lists the arrays a file has.

**JSON.** `user.name` is the key `name` in the object `user`. An object or array is a `json` value: it can be selected and written out again as JSON.

**Parquet.** The types come from the file, and only the columns that a query uses are read. Structs work as JSON objects do (`user.name`), lists as arrays, and maps as objects.

- Dates and times are text, such as `2026-12-31` and `2026-12-31 10:00:00.5`. Times with a time zone are in UTC.
- Decimals are `double`, so ones with more than 15 digits are rounded. NaN and infinity are null.
- Binary values that aren't text are written as hex.
- It reads files compressed with Snappy, gzip, Zstandard, and LZ4, but not Brotli or LZO, or encrypted files.

Written Parquet files are compressed with Snappy, and have the statistics that let `WHERE` skip parts of them.

- A text column is stored as dates if all its values are written `2026-12-31`, or as timestamps if they're all written `2026-12-31 10:00:00`, with or without a fraction. They read back as the same text. To keep one as text, add something to it: `day || ' ' as day`.
- Objects are stored as structs and arrays as lists, so other tools can query inside them. A key that only some of the objects have is null in the others. Where values have nothing in common, such as an object in one row and a number in another, or objects have more than 200 different keys, they're stored as JSON text. To store all of a column that way, use `cast(data as text) as data`.

## SQL

```text
[WITH name AS (query), ...]
SELECT [DISTINCT] ... FROM file | (query) [alias]
[[LEFT] JOIN file [alias] ON ... | USING (...)] [, UNNEST(column) [alias]]
[WHERE ...] [GROUP BY ...] [HAVING ...] [ORDER BY ... [DESC] [NULLS FIRST]] [LIMIT n] [OFFSET n]
```

| | |
| --- | --- |
| Operators | `+ - * / %`, `\|\|`, `= <> < <= > >=`, `AND OR NOT`, `IS NULL`, `IN (...)`, `BETWEEN`, `LIKE`, `ILIKE`, `CASE`, `CAST(x AS type)` |
| Aggregates | `COUNT(*)`, `COUNT(x)`, `COUNT(DISTINCT x)`, `SUM`, `AVG`, `MIN`, `MAX` |
| Text | `LOWER`, `UPPER`, `TRIM`, `LENGTH`, `SUBSTR`, `REPLACE`, `CONCAT`, `REGEXP_MATCHES` |
| Numbers | `ABS`, `ROUND`, `FLOOR`, `CEIL` |
| Nulls | `COALESCE`, `NULLIF` |

- `/` always gives a double: `1 / 2` is `0.5`. Dividing by zero gives null, and so does a `CAST` that doesn't make sense.
- Column names match whatever their case. Put one with spaces in double quotes: `"First Name"`.
- Nulls sort last, unless you say `NULLS FIRST`.

### Joins

```sql
select u.name, sum(o.total) as spent
from users.csv u
join orders.json o on o.user_id = u.id
group by u.name
```

Any number of files can be joined, in any mix of formats, with `JOIN`, `LEFT JOIN`, and `CROSS JOIN` (or a comma). Without an alias, a file's name stands for it: `users.name` for `users.csv`, and `books.title` for `library.json:books`. `RIGHT JOIN` and `FULL JOIN` aren't supported yet.

One file is read a part at a time, and the others are kept in memory. That's the largest one, unless there's a `LEFT JOIN`: then it's the first, so put the largest first if you can. Joins are quick when `ON` has an `=` between the files. With only other conditions, every pair of rows is tried.

The order of a join's rows isn't fixed unless there's an `ORDER BY`.

### Arrays inside rows

`UNNEST` makes a row of each element of a JSON array, or of a list in a Parquet file:

```sql
select b.title, c.title as chapter
from library.json:books b, unnest(b.chapters) c
```

If the elements are objects, their keys are its columns. Otherwise the alias is the element itself: `from posts.json p, unnest(p.tags) tag where tag = 'sql'`. A row whose array is empty or missing is left out, unless you write `LEFT JOIN UNNEST(...)`. An array inside an element can be unnested in turn.

### Queries inside queries

A query in brackets can go in `FROM`, or `WITH` can give it a name:

```sql
with spending as (select user_id, sum(total) as spent from orders.json group by user_id)
select u.name, s.spent
from users.csv u join spending s on s.user_id = u.id
where s.spent > (select avg(spent) from spending)
```

It can also be a value, as above, or come after `IN` or `EXISTS`:

```sql
select name from users.csv u
where not exists (select 1 from orders.json o where o.user_id = u.id)
```

As here, an inner query's `WHERE` can refer to the outer query, but only with `=`. It's still run once, not once for each row.

The rows of a query in `FROM` or `WITH` are kept in memory, so select only the columns you need from a large file. A name from `WITH` comes before a file of the same name: quote the name to mean the file. `WITH RECURSIVE` isn't supported.

### Window functions

```sql
select * from (
    select name, country, age, row_number() over (partition by country order by age desc) as place
    from users.csv
)
where place <= 3
```

| | |
| --- | --- |
| Places | `ROW_NUMBER`, `RANK`, `DENSE_RANK`, `PERCENT_RANK`, `CUME_DIST`, `NTILE(n)` |
| Other rows | `LAG(x, n, default)`, `LEAD(x, n, default)`, `FIRST_VALUE`, `LAST_VALUE`, `NTH_VALUE(x, n)` |
| Aggregates | `COUNT`, `SUM`, `AVG`, `MIN`, `MAX`, but not with `DISTINCT` |

`OVER` can say which rows to use: `sum(x) over (order by day rows between 6 preceding and current row)`. With `RANGE`, the ends can only be `UNBOUNDED` or `CURRENT ROW`. `GROUPS` and `WINDOW` aren't supported.

The rows are kept in memory. Processes share the work if there are many rows and more than one partition. If the query around it only wants the first rows of each partition, as with `where r <= 3` on a `ROW_NUMBER()` or `RANK()`, the others are left out as the file is read.

### Changing files

```sql
insert into users.csv (name, age) values ('Ada', 36), ('Bo', 41)
insert into users.csv select name, age from new.json
update users.csv set age = age + 1, country = 'GB' where name = 'Ada'
delete from users.csv where age is null
```

These change the file itself, and there's no undo. Without `WHERE`, `UPDATE` and `DELETE` go for every row. To see first which rows those are, run a `SELECT` with the same `WHERE`.

- **CSV and JSON:** only the records and values that change are written anew. Everything else keeps its exact bytes, such as `1.50`, quotes, spaces, and line breaks. In JSON, `set user.name = 'Ada'` sets a key inside an object, and `data.json:users` changes an array inside a file.
- **Parquet:** the file is written again, with the same columns and types, except that ints and floats of fewer bits become 64-bit. A file with columns that peeq can't write back exactly, such as decimals, maps, or times with a time zone, isn't changed: you get an error instead. A list or struct can be inserted as JSON: `values ('["a", "b"]')`.
- A new file takes the old one's place once it's complete, so if something goes wrong, the old one is still there. That takes as much free disk space as the file.
- Two changes to a file at the same time aren't kept apart: one may be lost.
- The columns have to exist already. To add one, write a new file: `peeq "select *, 0 as score from users.csv" -o users.csv`.
- Gzipped files and standard input can't be changed.

### Not yet

It doesn't do `UNION`, `RIGHT JOIN`, or `FULL JOIN`.

## Options

| Option | Does |
| --- | --- |
| `-o`, `--output <file>` | Writes the rows to a `.csv`, `.tsv`, `.json`, `.jsonl`, or `.parquet` file. It may be the one that's read: it's replaced once the query has finished |
| `-f`, `--format <format>` | Writes them as `table` (the default), `csv`, `tsv`, `json`, `jsonl`, or `parquet` |
| `-i`, `--input <format>` | Says what the file is: `csv`, `tsv`, `json`, `jsonl`, or `parquet` |
| `-d`, `--delimiter <char>` | Says what's between a CSV file's fields |
| `--no-header` | The first line isn't names: the columns are `column1`, `column2`, and so on |
| `-j`, `--jobs <count>` | How many processes to use (default: one per core) |

In a join, `-i`, `-d`, and `--no-header` go for every file.

A table cuts long text to 60 characters. The other formats never do.

It exits with 0, 1 if the query can't be run, or 2 if the options are wrong.

## In your own programs

```sh
qiq get github.com/qiq-dev/peeq
```

```qiq
import query from "github.com/qiq-dev/peeq";

foreach (query("select name, age from 'users.csv' where age > 30") as row) {
    println(row->getString("name"), row->getInt("age"));
}
```

Rows have `getString`, `getInt`, `getDouble`, and `getBool`, and each has a form such as `getIntOrNull` for columns with nulls. `toJson` lets `json_decode` make objects of your own class:

```qiq
class User {
    function __construct(public string name, public int age) {}
}

User[] users = json_decode(query("select name, age from 'users.csv' where age is not null")->toJson());
```

Use `Query` for values that come from elsewhere. They go in `?` placeholders, never into the SQL, so they can't change what it does:

```qiq
import Query from "github.com/qiq-dev/peeq";

int written = new Query("select * from 'users.csv' where country = ? and age > ?")
    ->bindString(country)
    ->bindInt(30)
    ->writeTo("found.json");
```

`execute` runs an `INSERT`, `UPDATE`, or `DELETE`, and returns how many rows it's about:

```qiq
int deleted = new Query("delete from 'users.csv' where name = ?")->bindString(name)->execute();
```

`Query` also has `format`, `delimiter`, `noHeader`, and `jobs`, for the options above. `export(sql, path)` is short for `new Query(sql)->writeTo(path)`, and `describe(path)` lists a file's columns.

Anything that goes wrong throws `QueryException`, from `"github.com/qiq-dev/peeq/errors"`, with a message that says what and, for bad data, on which line.

The rows of `query` are kept in memory. `writeTo` can write any number of them, unless the query has `ORDER BY`, `GROUP BY`, `LIMIT`, or a window function.

## Speed

Against [DuckDB](https://duckdb.org/) 1.4.3, the fastest tool of this kind that we know of, on an Intel i7-1165G7 (4 cores, 8 threads):

| Query | peeq | DuckDB |
| --- | ---: | ---: |
| Count a small file (20,000 rows, 1 MB) | 0.01 s | 0.07 s |
| Count the rows of a CSV file | 0.25 s | 0.44 s |
| Group them into 8 groups | 0.44 s | 0.56 s |
| Group a JSON Lines file into 8 groups | 0.44 s | 0.33 s |
| Find one row, with all its columns | 0.89 s | 0.72 s |
| Group them into 200,000 groups | 0.60 s | 0.65 s |
| Count the rows with some text in them (`LIKE`) | 0.56 s | 0.46 s |
| Join them to 200,000 users, and group by team | 0.58 s | 0.68 s |
| Count the rows above the average (a query as a value) | 0.66 s | 0.89 s |
| Count the rows whose user is `IN` another file's | 0.35 s | 0.57 s |
| Average of each row and the 6 before it | 1.26 s | 0.80 s |
| The top 3 rows of each of 8 groups | 0.48 s | 1.35 s |
| `LAG` for each of 200,000 users | 1.42 s | 0.97 s |

The CSV file has 5 million rows (268 MB) and the JSON Lines file 2 million (207 MB). Both are made up, and were already in the disk cache. Each time is the best of four or five, with the laptop on battery; plugged in, both programs are faster.

DuckDB does far more, and is quicker at most window functions and at reading Parquet. peeq is 4 MB to its 57 MB, and starts faster.

On a Parquet file with the CSV file's 5 million rows (73 MB):

| Query | peeq | DuckDB |
| --- | ---: | ---: |
| Count the rows | 0.01 s | 0.02 s |
| Group them into 8 groups | 0.10 s | 0.05 s |
| Find one row, with all its columns | 0.03 s | 0.03 s |
| Group them into 200,000 groups | 0.30 s | 0.20 s |
| Count the rows with some text in them (`LIKE`) | 0.06 s | 0.03 s |
| Join them to 200,000 users, and group by team | 0.27 s | 0.20 s |
| The top 3 rows of each of 8 groups | 0.15 s | 0.85 s |
| `LAG` for each of 200,000 users | 1.15 s | 0.42 s |

`WHERE` makes Parquet files quicker to read. Groups of rows are skipped if the file's own statistics show that none can match, which works best when the file is sorted by the column. The columns that `WHERE` doesn't use are only read where some row does match.

Converting a CSV file of 5 million rows to Parquet took peeq 1.2 s and DuckDB 0.8 s (302 MB, with dates). The files were 119 MB and 105 MB.

A large file is shared among processes, except for a gzipped one, or a JSON array that doesn't start each object on a new line.

## Running the tests

```sh
qiq test
```

## License

MIT: see [LICENSE](LICENSE).
