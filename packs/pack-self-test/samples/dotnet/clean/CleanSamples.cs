using System.Globalization;

namespace SelfTest.Clean;

/// <summary>Clean sample that satisfies the editorconfig pack.</summary>
public sealed class CleanSamples
{
    private static readonly string[] _tags = ["alpha", "beta"];

    /// <summary>Creates the sample with a seed value.</summary>
    /// <param name="seed">Seed value.</param>
    public CleanSamples(int seed) => Seed = seed;

    /// <summary>Gets the seed value.</summary>
    public int Seed { get; }

    /// <summary>Returns the seed doubled.</summary>
    /// <returns>The doubled seed.</returns>
    public int DoubleSeed() => Seed * 2;

    /// <summary>Joins the static tags.</summary>
    /// <returns>The joined tags.</returns>
    public static string JoinTags() => string.Join(",", _tags);

    /// <summary>Returns two sample numbers derived from the seed.</summary>
    /// <returns>The sample numbers.</returns>
    public IReadOnlyList<int> SampleNumbers() => [Seed, Seed + 1];

    /// <summary>Classifies the seed by sign.</summary>
    /// <returns>The classification label.</returns>
    public string Classify()
    {
        var label = Seed switch
        {
            < 0 => "negative",
            0 => "zero",
            _ => "positive",
        };
        return label;
    }

    /// <summary>Parses a number, falling back to the seed.</summary>
    /// <param name="text">Text to parse.</param>
    /// <returns>The parsed number or the seed.</returns>
    public int ParseOrSeed(string text)
    {
        try
        {
            return int.Parse(text, CultureInfo.InvariantCulture);
        }
        catch (FormatException)
        {
            return Seed;
        }
    }

    /// <summary>Waits briefly and returns the seed.</summary>
    /// <param name="cancellationToken">Token to cancel the wait.</param>
    /// <returns>The seed value.</returns>
    public async Task<int> GetSeedAsync(CancellationToken cancellationToken = default)
    {
        await Task.Delay(1, cancellationToken).ConfigureAwait(false);
        return Seed;
    }
}
