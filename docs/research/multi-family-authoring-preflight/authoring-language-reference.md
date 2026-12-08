# Aether prefix syntax for the public model calibration

This compact reference is shared verbatim between tool conditions. It is
not an answer to a study task. The code block is executable and checked
through the normal CLI. Do not show either arm the evaluation answers.

Use operator first: `sum left right`, `difference left right`,
`product left right`, and `less left right`. For example, subtract 3
from `amount` with `difference amount 3`, never `amount - 3`.
`less 10 amount` means that the amount is greater than 10; flipping
the operands reverses the condition.

Use two more spaces inside a `choose` branch, declare bindings before
the branch, and use `revise` to change an existing mutable binding. A weave
returns with `yield` at its outer indentation. Write a local call as
`call helper argument`; use `call alias.helper argument` for an imported
weave. Do not write parentheses or commas around call arguments.

```aether
world syntax_reference

weave net_weight [gross: Whole, tare: Whole] -> Whole:
  yield difference gross tare

weave band [degrees: Whole] -> Whole:
  bind mutable label <- 1
  choose less 10 degrees:
    revise label <- 2
  yield label

weave main [] -> Whole:
  bind weight <- call net_weight 14 3
  bind low <- call band 10
  bind high <- call band 11
  bind scaled <- product high 10
  bind score <- sum weight scaled
  yield sum score low
```

The example returns 32: the net weight is 11, the lower band remains 1,
and the upper band evaluates to 2. A compiling program can still have
the wrong behavior. Verify both sides of each condition.
