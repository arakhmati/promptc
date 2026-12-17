#[derive(Default)]
pub struct Metrics {
    pub minimum: i64,
    pub maximum: i64,
    pub variation: i64,
    pub energy: i64,
}

pub fn analyze(samples: &[i64]) -> Metrics {
    let Some(&first) = samples.first() else {
        return Metrics::default();
    };
    assert!(samples.len() <= i32::MAX as usize, "too many PCM samples");

    let mut result = Metrics {
        minimum: first,
        maximum: first,
        ..Metrics::default()
    };
    let mut previous = first;
    for &sample in samples {
        assert!(i16::try_from(sample).is_ok(), "expected signed 16-bit PCM");
        result.minimum = result.minimum.min(sample);
        result.maximum = result.maximum.max(sample);
        result.variation += (sample - previous).abs();
        result.energy += sample * sample;
        previous = sample;
    }
    result
}
