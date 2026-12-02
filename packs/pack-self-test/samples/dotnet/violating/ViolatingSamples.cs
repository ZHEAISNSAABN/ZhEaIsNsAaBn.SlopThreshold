namespace SelfTest.Violating
{
    /// <summary>Violating sample: members break mined Sonar/Roslyn rules on purpose.</summary>
    public sealed class ViolatingSamples
    {
        /// <summary>Uses async as an identifier (S2306).</summary>
        /// <param name="async">Deliberately misnamed parameter.</param>
        /// <returns>The value unchanged.</returns>
        public int UseAsyncIdentifier(int async) => async;

        /// <summary>Uses await as an identifier (S2306).</summary>
        /// <returns>The identifier value.</returns>
        public int UseAwaitIdentifier()
        {
            int await = 7;
            return await;
        }

        /// <summary>Too many parameters (S107, threshold 7).</summary>
        /// <param name="first">First addend.</param>
        /// <param name="second">Second addend.</param>
        /// <param name="third">Third addend.</param>
        /// <param name="fourth">Fourth addend.</param>
        /// <param name="fifth">Fifth addend.</param>
        /// <param name="sixth">Sixth addend.</param>
        /// <param name="seventh">Seventh addend.</param>
        /// <param name="eighth">Eighth addend.</param>
        /// <returns>The sum of all addends.</returns>
        public int TooManyParameters(int first, int second, int third, int fourth, int fifth, int sixth, int seventh, int eighth) => first + second + third + fourth + fifth + sixth + seventh + eighth;

        /// <summary>Block body that should be expression-bodied (IDE0022).</summary>
        /// <returns>The answer.</returns>
        public int GetAnswer()
        {
            return 42;
        }

        /// <summary>Constant array argument (CA1861).</summary>
        /// <param name="target">Value to find.</param>
        /// <returns>True when the value is in the sample set.</returns>
        public bool ContainsSample(int target) => Contains(new[] { 1, 2, 3 }, target);

        /// <summary>
        /// Cognitive complexity (S3776), nested ternary (S3358), general catch
        /// (CA1031), missing ConfigureAwait (CA2007) and a constant array
        /// argument (CA1861) in one method.
        /// </summary>
        /// <param name="seed">Seed value.</param>
        /// <returns>The computed total.</returns>
        public async Task<int> ProcessAsync(int seed)
        {
            try
            {
                await Task.Delay(1);
                string joined = string.Join(",", new[] { "a", "b" });
                int total = seed;
                for (int i = 0; i < 3; i++)
                {
                    for (int j = 0; j < 3; j++)
                    {
                        if (i > 0 && j > 0 || seed > 10)
                        {
                            if (i == j)
                            {
                                total += 1;
                            }
                            else if (i < j)
                            {
                                total += 2;
                            }
                            else
                            {
                                total += 3;
                            }

                            total += i > j ? (j > 1 ? 5 : 6) : 7;
                        }
                        else if (seed < 0)
                        {
                            total -= 1;
                        }

                        while (total > 100)
                        {
                            total -= 10;
                        }
                    }
                }

                switch (seed)
                {
                    case 0:
                        total += 1;
                        break;
                    case 1:
                        total += 2;
                        break;
                    default:
                        total += joined.Length;
                        break;
                }

                return total;
            }
            catch (Exception ex)
            {
                return ex.Message.Length;
            }
        }

        private static bool Contains(int[] values, int target)
        {
            foreach (int value in values)
            {
                if (value == target)
                {
                    return true;
                }
            }

            return false;
        }
    }
}
