pub const PRICE_FLOOR_CENTS: u64 = 1;
pub const PRICE_CEIL_CENTS: u64 = 99_999_999;
pub const SLICE_TARGET: u64 = 2_400;
pub const MAX_COUNT_PROBES_PER_RETAILER: usize = 200;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PriceRange {
    pub lo_cents: u64,
    pub hi_cents: u64,
}

impl PriceRange {
    pub const PRICED: PriceRange = PriceRange {
        lo_cents: PRICE_FLOOR_CENTS,
        hi_cents: PRICE_CEIL_CENTS,
    };

    pub fn fq_value(&self) -> String {
        format!(
            "P:[{} TO {}]",
            format_cents(self.lo_cents),
            format_cents(self.hi_cents)
        )
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PriceSlice {
    pub range: PriceRange,
    pub count: u64,
}

pub fn format_cents(cents: u64) -> String {
    format!("{}.{:02}", cents / 100, cents % 100)
}

pub fn slice_query(category: &str, range: PriceRange) -> String {
    format!("{category} {}", range.fq_value())
}

fn parse_cents(s: &str) -> Option<u64> {
    let (int_part, frac_part) = s.split_once('.')?;
    if int_part.is_empty() || frac_part.len() != 2 {
        return None;
    }
    let int_val: u64 = int_part.parse().ok()?;
    let frac_val: u64 = frac_part.parse().ok()?;
    int_val.checked_mul(100)?.checked_add(frac_val)
}

pub fn parse_slice_query(query: &str) -> Option<(&str, PriceRange)> {
    let idx = query.rfind(" P:[")?;
    let category = &query[..idx];
    if category.is_empty() {
        return None;
    }
    let rest = &query[idx + 4..];
    let rest = rest.strip_suffix(']')?;
    let (lo_str, hi_str) = rest.split_once(" TO ")?;
    let lo_cents = parse_cents(lo_str)?;
    let hi_cents = parse_cents(hi_str)?;
    if lo_cents > hi_cents {
        return None;
    }
    Some((category, PriceRange { lo_cents, hi_cents }))
}

pub fn split_point(range: PriceRange) -> Option<u64> {
    if range.lo_cents == range.hi_cents {
        return None;
    }
    let ga = range.lo_cents.max(100);
    let gb = range.hi_cents.min(1_000_000);
    let m = if ga < gb {
        ((ga as f64 * gb as f64).sqrt()).round() as u64
    } else {
        (range.lo_cents + range.hi_cents) / 2
    };
    Some(m.clamp(range.lo_cents, range.hi_cents - 1))
}

pub fn merge_adjacent(slices: Vec<PriceSlice>, target: u64) -> Vec<PriceSlice> {
    if slices.is_empty() {
        return Vec::new();
    }
    let mut result = Vec::new();
    let mut current = slices[0];
    for s in slices.into_iter().skip(1) {
        if current.count + s.count <= target {
            current = PriceSlice {
                range: PriceRange {
                    lo_cents: current.range.lo_cents,
                    hi_cents: s.range.hi_cents,
                },
                count: current.count + s.count,
            };
        } else {
            result.push(current);
            current = s;
        }
    }
    result.push(current);
    result
}

pub async fn split_by_price<F, Fut>(
    priced_total: u64,
    mut count: F,
    probes_left: &mut usize,
) -> anyhow::Result<Vec<PriceSlice>>
where
    F: FnMut(PriceRange) -> Fut,
    Fut: std::future::Future<Output = anyhow::Result<u64>>,
{
    if priced_total <= SLICE_TARGET {
        return Ok(vec![PriceSlice {
            range: PriceRange::PRICED,
            count: priced_total,
        }]);
    }

    let mut completed = Vec::new();
    let mut stack = vec![(PriceRange::PRICED, priced_total)];

    while let Some((range, n)) = stack.pop() {
        if n <= SLICE_TARGET {
            completed.push(PriceSlice { range, count: n });
            continue;
        }
        let maybe_m = split_point(range);
        if maybe_m.is_none() {
            completed.push(PriceSlice { range, count: n });
            continue;
        }
        if *probes_left == 0 {
            tracing::warn!(
                "Probe budget exhausted splitting range {:?}; keeping as single slice",
                range
            );
            completed.push(PriceSlice { range, count: n });
            continue;
        }

        let m = maybe_m.unwrap();
        let left = PriceRange {
            lo_cents: range.lo_cents,
            hi_cents: m,
        };
        let right = PriceRange {
            lo_cents: m + 1,
            hi_cents: range.hi_cents,
        };

        *probes_left -= 1;
        let nl = count(left).await?.min(n);
        let nr = n - nl;

        stack.push((right, nr));
        stack.push((left, nl));
    }

    completed.sort_by_key(|s| s.range.lo_cents);
    Ok(merge_adjacent(completed, SLICE_TARGET))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn price_range_formats_two_decimals() {
        assert_eq!(
            PriceRange {
                lo_cents: 1,
                hi_cents: 2540
            }
            .fq_value(),
            "P:[0.01 TO 25.40]"
        );
        assert_eq!(PriceRange::PRICED.fq_value(), "P:[0.01 TO 999999.99]");
    }

    #[test]
    fn slice_query_round_trips_and_rejects_malformed() {
        let r = PriceRange {
            lo_cents: 1,
            hi_cents: 2540,
        };
        assert_eq!(slice_query("C:/620/", r), "C:/620/ P:[0.01 TO 25.40]");
        assert_eq!(
            parse_slice_query("C:/620/ P:[0.01 TO 25.40]"),
            Some(("C:/620/", r))
        );
        assert_eq!(parse_slice_query("C:/620/"), None);
        assert_eq!(parse_slice_query("C:/620/ P:[1 TO 2]"), None); // sin dos decimales
        assert_eq!(parse_slice_query("C:/620/ P:[2.00 TO 1.00]"), None); // lo > hi
    }

    #[test]
    fn split_point_uses_geometric_mean_between_one_and_ten_thousand_soles() {
        assert_eq!(split_point(PriceRange::PRICED), Some(10_000));
        assert_eq!(
            split_point(PriceRange {
                lo_cents: 1,
                hi_cents: 10_000
            }),
            Some(1_000)
        );
        assert_eq!(
            split_point(PriceRange {
                lo_cents: 1,
                hi_cents: 1_000
            }),
            Some(316)
        );
        assert_eq!(
            split_point(PriceRange {
                lo_cents: 1,
                hi_cents: 100
            }),
            Some(50)
        );
        assert_eq!(
            split_point(PriceRange {
                lo_cents: 7,
                hi_cents: 8
            }),
            Some(7)
        );
        assert_eq!(
            split_point(PriceRange {
                lo_cents: 7,
                hi_cents: 7
            }),
            None
        );
    }

    #[test]
    fn merge_adjacent_joins_neighbours_up_to_target() {
        let input = vec![
            PriceSlice {
                range: PriceRange {
                    lo_cents: 1,
                    hi_cents: 100,
                },
                count: 1000,
            },
            PriceSlice {
                range: PriceRange {
                    lo_cents: 101,
                    hi_cents: 200,
                },
                count: 1000,
            },
            PriceSlice {
                range: PriceRange {
                    lo_cents: 201,
                    hi_cents: 300,
                },
                count: 1000,
            },
            PriceSlice {
                range: PriceRange {
                    lo_cents: 301,
                    hi_cents: 400,
                },
                count: 0,
            },
        ];
        let merged = merge_adjacent(input, 2400);
        assert_eq!(
            merged,
            vec![
                PriceSlice {
                    range: PriceRange {
                        lo_cents: 1,
                        hi_cents: 200,
                    },
                    count: 2000,
                },
                PriceSlice {
                    range: PriceRange {
                        lo_cents: 201,
                        hi_cents: 400,
                    },
                    count: 1000,
                },
            ]
        );
    }

    #[tokio::test]
    async fn split_by_price_returns_one_slice_without_probes_when_total_fits() {
        let mut probes_left = 200;
        let count_fn = |_range: PriceRange| async {
            panic!("count_fn should not be called when total <= SLICE_TARGET");
            #[allow(unreachable_code)]
            Ok(0)
        };
        let res = split_by_price(2400, count_fn, &mut probes_left)
            .await
            .unwrap();
        assert_eq!(
            res,
            vec![PriceSlice {
                range: PriceRange::PRICED,
                count: 2400,
            }]
        );
        assert_eq!(probes_left, 200);
    }

    #[tokio::test]
    async fn split_by_price_covers_whole_range_with_slices_under_target() {
        // 3,000 entre 100 y 999 céntimos, 2,000 entre 1,000 y 9,999, y 1,000 entre 10,000 y 99,999
        let mut prices = Vec::new();
        for i in 0..3000 {
            prices.push(100 + (i % 900));
        }
        for i in 0..2000 {
            prices.push(1000 + (i % 9000));
        }
        for i in 0..1000 {
            prices.push(10000 + (i % 90000));
        }

        let mut probes_left = 200;
        let prices_ref = &prices;
        let count_fn = |range: PriceRange| async move {
            let cnt = prices_ref
                .iter()
                .filter(|&&p| p >= range.lo_cents && p <= range.hi_cents)
                .count() as u64;
            Ok(cnt)
        };

        let slices = split_by_price(6000, count_fn, &mut probes_left)
            .await
            .unwrap();

        assert_eq!(slices.first().unwrap().range.lo_cents, 1);
        assert_eq!(slices.last().unwrap().range.hi_cents, 99_999_999);

        let mut total_sum = 0;
        for i in 0..slices.len() {
            let s = &slices[i];
            assert!(
                s.count <= 2400,
                "slice count {} exceeded target 2400",
                s.count
            );
            let real_count = prices
                .iter()
                .filter(|&&p| p >= s.range.lo_cents && p <= s.range.hi_cents)
                .count() as u64;
            assert_eq!(s.count, real_count);
            total_sum += s.count;

            if i > 0 {
                assert_eq!(s.range.lo_cents, slices[i - 1].range.hi_cents + 1);
            }
        }
        assert_eq!(total_sum, 6000);
        assert!(
            200 - probes_left <= 20,
            "used too many probes: {}",
            200 - probes_left
        );
    }

    #[tokio::test]
    async fn split_by_price_keeps_unsplittable_single_price_block() {
        // 3,000 precios en 990 y 100 en 5,000
        let mut prices = vec![990u64; 3000];
        prices.extend(vec![5000u64; 100]);

        let mut probes_left = 200;
        let prices_ref = &prices;
        let count_fn = |range: PriceRange| async move {
            let cnt = prices_ref
                .iter()
                .filter(|&&p| p >= range.lo_cents && p <= range.hi_cents)
                .count() as u64;
            Ok(cnt)
        };

        let slices = split_by_price(3100, count_fn, &mut probes_left)
            .await
            .unwrap();

        assert_eq!(slices.first().unwrap().range.lo_cents, 1);
        assert_eq!(slices.last().unwrap().range.hi_cents, 99_999_999);

        let mut has_990_block = false;
        let mut total_sum = 0;
        for i in 0..slices.len() {
            let s = &slices[i];
            total_sum += s.count;
            if s.range.lo_cents == 990 && s.range.hi_cents == 990 {
                assert_eq!(s.count, 3000);
                has_990_block = true;
            }
            if i > 0 {
                assert_eq!(s.range.lo_cents, slices[i - 1].range.hi_cents + 1);
            }
        }
        assert!(has_990_block, "missing lo==hi==990 slice");
        assert_eq!(total_sum, 3100);
    }

    #[tokio::test]
    async fn split_by_price_stops_when_probe_budget_is_exhausted() {
        let mut prices = Vec::new();
        for i in 0..6000 {
            prices.push(100 + i);
        }
        let mut probes_left = 1;
        let mut call_count = 0;
        let prices_ref = &prices;
        let count_fn = |range: PriceRange| {
            call_count += 1;
            async move {
                let cnt = prices_ref
                    .iter()
                    .filter(|&&p| p >= range.lo_cents && p <= range.hi_cents)
                    .count() as u64;
                Ok(cnt)
            }
        };

        let slices = split_by_price(6000, count_fn, &mut probes_left)
            .await
            .unwrap();
        assert_eq!(call_count, 1);
        assert_eq!(probes_left, 0);
        assert_eq!(slices.first().unwrap().range.lo_cents, 1);
        assert_eq!(slices.last().unwrap().range.hi_cents, 99_999_999);
        for i in 1..slices.len() {
            assert_eq!(slices[i].range.lo_cents, slices[i - 1].range.hi_cents + 1);
        }
    }

    #[tokio::test]
    async fn split_by_price_tolerates_drift_where_left_exceeds_parent() {
        let mut probes_left = 200;
        let priced_total = 10000;
        // count returns priced_total + 50 always
        let count_fn = |_range: PriceRange| async move { Ok(priced_total + 50) };

        let slices = split_by_price(priced_total, count_fn, &mut probes_left)
            .await
            .unwrap();

        assert_eq!(slices.first().unwrap().range.lo_cents, 1);
        assert_eq!(slices.last().unwrap().range.hi_cents, 99_999_999);
        for i in 1..slices.len() {
            assert_eq!(slices[i].range.lo_cents, slices[i - 1].range.hi_cents + 1);
        }
        let total_sum: u64 = slices.iter().map(|s| s.count).sum();
        assert_eq!(total_sum, priced_total);
        assert!(
            200 - probes_left <= 30,
            "used too many probes: {}",
            200 - probes_left
        );
    }
}
